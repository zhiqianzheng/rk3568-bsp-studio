#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <set>
#include <string>
#include <vector>

#include "rknn_api.h"

namespace vision {

struct Detection {
    int cls_id = 0;
    std::string label;
    float score = 0.0f;
    float x = 0.0f; // normalized [0, 1]
    float y = 0.0f;
    float w = 0.0f;
    float h = 0.0f;
};

struct LetterboxInfo {
    int src_w = 640;
    int src_h = 480;
    int dst_w = 640;
    int dst_h = 640;
    int scaled_w = 640;
    int scaled_h = 480;
    int x_pad = 0;
    int y_pad = 80;
    float scale = 1.0f;

    static LetterboxInfo compute(int sw, int sh, int dw, int dh) {
        LetterboxInfo lb;
        lb.src_w = sw;
        lb.src_h = sh;
        lb.dst_w = dw;
        lb.dst_h = dh;
        lb.scale = std::min(static_cast<float>(dw) / sw, static_cast<float>(dh) / sh);
        // Align to even pixels for RGA2.
        lb.scaled_w = (static_cast<int>(std::round(sw * lb.scale)) & ~1);
        lb.scaled_h = (static_cast<int>(std::round(sh * lb.scale)) & ~1);
        lb.x_pad = ((dw - lb.scaled_w) / 2) & ~1;
        lb.y_pad = ((dh - lb.scaled_h) / 2) & ~1;
        return lb;
    }
};

class RknnYolov8ZeroCopy {
public:
    static constexpr int kSlots = 2;

    ~RknnYolov8ZeroCopy() { release(); }

    bool init(const std::string& model_path, const std::string& labels_path) {
        load_labels(labels_path);

        FILE* fp = std::fopen(model_path.c_str(), "rb");
        if (!fp) {
            std::fprintf(stderr, "RKNN: failed to open %s\n", model_path.c_str());
            return false;
        }
        std::fseek(fp, 0, SEEK_END);
        long sz = std::ftell(fp);
        std::fseek(fp, 0, SEEK_SET);
        std::vector<uint8_t> model_data(static_cast<size_t>(sz));
        if (std::fread(model_data.data(), 1, model_data.size(), fp) != model_data.size()) {
            std::fclose(fp);
            return false;
        }
        std::fclose(fp);

        int ret = rknn_init(&ctx_, model_data.data(), static_cast<uint32_t>(model_data.size()), 0, nullptr);
        if (ret < 0) {
            std::fprintf(stderr, "RKNN: rknn_init failed ret=%d\n", ret);
            return false;
        }

        ret = rknn_query(ctx_, RKNN_QUERY_IN_OUT_NUM, &io_num_, sizeof(io_num_));
        if (ret != RKNN_SUCC || io_num_.n_input < 1) {
            std::fprintf(stderr, "RKNN: query io_num failed ret=%d\n", ret);
            return false;
        }

        std::memset(&in_attr_, 0, sizeof(in_attr_));
        in_attr_.index = 0;
        ret = rknn_query(ctx_, RKNN_QUERY_INPUT_ATTR, &in_attr_, sizeof(in_attr_));
        if (ret != RKNN_SUCC) return false;

        if (in_attr_.fmt == RKNN_TENSOR_NCHW) {
            model_c_ = in_attr_.dims[1];
            model_h_ = in_attr_.dims[2];
            model_w_ = in_attr_.dims[3];
        } else {
            model_h_ = in_attr_.dims[1];
            model_w_ = in_attr_.dims[2];
            model_c_ = in_attr_.dims[3];
        }

        // Configure zero-copy input tensor attributes (UINT8 NHWC RGB888, driver handles quant).
        in_attr_.type = RKNN_TENSOR_UINT8;
        in_attr_.fmt = RKNN_TENSOR_NHWC;
        in_attr_.pass_through = 0;
        uint32_t in_bytes = static_cast<uint32_t>(model_w_ * model_h_ * model_c_);

        // Query native input size_with_stride just in case stride alignment > compact size.
        rknn_tensor_attr native_in{};
        native_in.index = 0;
        if (rknn_query(ctx_, RKNN_QUERY_NATIVE_INPUT_ATTR, &native_in, sizeof(native_in)) == RKNN_SUCC) {
            if (native_in.size_with_stride > in_bytes) {
                in_bytes = native_in.size_with_stride;
            }
        }

        for (int s = 0; s < kSlots; ++s) {
            in_mem_[s] = rknn_create_mem(ctx_, in_bytes);
            if (!in_mem_[s]) {
                std::fprintf(stderr, "RKNN: rknn_create_mem slot %d failed\n", s);
                return false;
            }
            // Pre-fill letterbox border color (114) once; RGA only overwrites the active rect.
            std::memset(in_mem_[s]->virt_addr, 114, in_bytes);
            rknn_mem_sync(ctx_, in_mem_[s], RKNN_MEMORY_SYNC_TO_DEVICE);
        }

        out_attrs_.resize(io_num_.n_output);
        for (uint32_t i = 0; i < io_num_.n_output; ++i) {
            std::memset(&out_attrs_[i], 0, sizeof(rknn_tensor_attr));
            out_attrs_[i].index = i;
            ret = rknn_query(ctx_, RKNN_QUERY_OUTPUT_ATTR, &out_attrs_[i], sizeof(rknn_tensor_attr));
            if (ret != RKNN_SUCC) return false;
        }
        is_quant_ = (out_attrs_[0].qnt_type == RKNN_TENSOR_QNT_AFFINE_ASYMMETRIC &&
                     out_attrs_[0].type == RKNN_TENSOR_INT8);

        std::fprintf(stderr,
                     "RKNN zero-copy ready: %dx%dx%d, outputs=%u, quant=%d, dmabuf_fds=[%d, %d]\n",
                     model_w_, model_h_, model_c_, io_num_.n_output, is_quant_ ? 1 : 0,
                     in_mem_[0]->fd, in_mem_[1]->fd);
        return true;
    }

    int model_width() const { return model_w_; }
    int model_height() const { return model_h_; }
    int input_dmabuf_fd(int slot) const { return in_mem_[slot] ? in_mem_[slot]->fd : -1; }
    void* input_virt_addr(int slot) const { return in_mem_[slot] ? in_mem_[slot]->virt_addr : nullptr; }

    // Run zero-copy inference on the given input DMA-BUF slot (already populated by RGA2).
    bool infer_slot(int slot, const LetterboxInfo& lb,
                    float conf_thresh, float nms_thresh,
                    std::vector<Detection>& out_dets) {
        out_dets.clear();
        if (!ctx_ || slot < 0 || slot >= kSlots || !in_mem_[slot]) return false;

        int ret = rknn_set_io_mem(ctx_, in_mem_[slot], &in_attr_);
        if (ret < 0) {
            std::fprintf(stderr, "RKNN: rknn_set_io_mem failed ret=%d\n", ret);
            return false;
        }

        ret = rknn_run(ctx_, nullptr);
        if (ret < 0) {
            std::fprintf(stderr, "RKNN: rknn_run failed ret=%d\n", ret);
            return false;
        }

        std::vector<rknn_output> outputs(io_num_.n_output);
        std::memset(outputs.data(), 0, outputs.size() * sizeof(rknn_output));
        for (uint32_t i = 0; i < io_num_.n_output; ++i) {
            outputs[i].index = i;
            outputs[i].want_float = is_quant_ ? 0 : 1;
        }
        ret = rknn_outputs_get(ctx_, io_num_.n_output, outputs.data(), nullptr);
        if (ret < 0) return false;

        post_process(outputs, lb, conf_thresh, nms_thresh, out_dets);
        rknn_outputs_release(ctx_, io_num_.n_output, outputs.data());
        return true;
    }

    void release() {
        for (int s = 0; s < kSlots; ++s) {
            if (in_mem_[s] && ctx_) {
                rknn_destroy_mem(ctx_, in_mem_[s]);
                in_mem_[s] = nullptr;
            }
        }
        if (ctx_) {
            rknn_destroy(ctx_);
            ctx_ = 0;
        }
    }

private:
    void load_labels(const std::string& path) {
        labels_.clear();
        std::ifstream ifs(path);
        std::string line;
        while (std::getline(ifs, line)) {
            if (!line.empty() && line.back() == '\r') line.pop_back();
            if (!line.empty()) labels_.push_back(line);
        }
        if (labels_.empty()) {
            labels_.push_back("object");
        }
    }

    static inline float deqnt_i8(int8_t q, int32_t zp, float scale) {
        return (static_cast<float>(q) - static_cast<float>(zp)) * scale;
    }

    static inline int8_t qnt_i8(float f, int32_t zp, float scale) {
        float v = (f / scale) + static_cast<float>(zp);
        if (v > 127.0f) return 127;
        if (v < -128.0f) return -128;
        return static_cast<int8_t>(v);
    }

    static void compute_dfl(const float* tensor, int dfl_len, float* box) {
        for (int b = 0; b < 4; ++b) {
            float exp_t[32];
            float exp_sum = 0.0f;
            float acc_sum = 0.0f;
            for (int i = 0; i < dfl_len; ++i) {
                exp_t[i] = std::exp(tensor[i + b * dfl_len]);
                exp_sum += exp_t[i];
            }
            for (int i = 0; i < dfl_len; ++i) {
                acc_sum += exp_t[i] / exp_sum * i;
            }
            box[b] = acc_sum;
        }
    }

    static float calc_iou(float x1, float y1, float w1, float h1,
                          float x2, float y2, float w2, float h2) {
        float xx1 = std::max(x1, x2);
        float yy1 = std::max(y1, y2);
        float xx2 = std::min(x1 + w1, x2 + w2);
        float yy2 = std::min(y1 + h1, y2 + h2);
        float inter = std::max(0.0f, xx2 - xx1 + 1.0f) * std::max(0.0f, yy2 - yy1 + 1.0f);
        float uni = (w1 + 1.0f) * (h1 + 1.0f) + (w2 + 1.0f) * (h2 + 1.0f) - inter;
        return uni > 0.0f ? inter / uni : 0.0f;
    }

    void post_process(const std::vector<rknn_output>& outputs,
                      const LetterboxInfo& lb,
                      float conf_thresh, float nms_thresh,
                      std::vector<Detection>& dets) {
        std::vector<float> boxes;
        std::vector<float> probs;
        std::vector<int> classes;

        const int branch_num = 3;
        const int output_per_branch = static_cast<int>(io_num_.n_output) / branch_num;
        const int dfl_len = static_cast<int>(out_attrs_[0].dims[1]) / 4;
        const int num_cls = static_cast<int>(labels_.size());

        for (int b = 0; b < branch_num; ++b) {
            int box_idx = b * output_per_branch;
            int score_idx = b * output_per_branch + 1;
            int sum_idx = (output_per_branch == 3) ? (b * output_per_branch + 2) : -1;

            int grid_h = static_cast<int>(out_attrs_[box_idx].dims[2]);
            int grid_w = static_cast<int>(out_attrs_[box_idx].dims[3]);
            int stride = model_h_ / grid_h;
            int grid_len = grid_h * grid_w;

            if (is_quant_) {
                const auto* box_t = static_cast<const int8_t*>(outputs[box_idx].buf);
                const auto* score_t = static_cast<const int8_t*>(outputs[score_idx].buf);
                const auto* sum_t = (sum_idx >= 0) ? static_cast<const int8_t*>(outputs[sum_idx].buf) : nullptr;

                int32_t box_zp = out_attrs_[box_idx].zp;
                float box_sc = out_attrs_[box_idx].scale;
                int32_t score_zp = out_attrs_[score_idx].zp;
                float score_sc = out_attrs_[score_idx].scale;
                int8_t score_th = qnt_i8(conf_thresh, score_zp, score_sc);
                int8_t sum_th = (sum_idx >= 0) ? qnt_i8(conf_thresh, out_attrs_[sum_idx].zp, out_attrs_[sum_idx].scale) : -128;

                for (int i = 0; i < grid_h; ++i) {
                    for (int j = 0; j < grid_w; ++j) {
                        int base = i * grid_w + j;
                        if (sum_t && sum_t[base] < sum_th) continue;

                        int max_c = -1;
                        int8_t max_s = -128;
                        int off = base;
                        for (int c = 0; c < num_cls; ++c) {
                            int8_t v = score_t[off];
                            if (v > score_th && (max_c < 0 || v > max_s)) {
                                max_s = v;
                                max_c = c;
                            }
                            off += grid_len;
                        }
                        if (max_c >= 0) {
                            float dfl_in[128];
                            float box4[4];
                            int boff = base;
                            for (int k = 0; k < dfl_len * 4; ++k) {
                                dfl_in[k] = deqnt_i8(box_t[boff], box_zp, box_sc);
                                boff += grid_len;
                            }
                            compute_dfl(dfl_in, dfl_len, box4);
                            float x1 = (-box4[0] + j + 0.5f) * stride;
                            float y1 = (-box4[1] + i + 0.5f) * stride;
                            float x2 = (box4[2] + j + 0.5f) * stride;
                            float y2 = (box4[3] + i + 0.5f) * stride;
                            boxes.push_back(x1);
                            boxes.push_back(y1);
                            boxes.push_back(x2 - x1);
                            boxes.push_back(y2 - y1);
                            probs.push_back(deqnt_i8(max_s, score_zp, score_sc));
                            classes.push_back(max_c);
                        }
                    }
                }
            } else {
                const auto* box_t = static_cast<const float*>(outputs[box_idx].buf);
                const auto* score_t = static_cast<const float*>(outputs[score_idx].buf);
                const auto* sum_t = (sum_idx >= 0) ? static_cast<const float*>(outputs[sum_idx].buf) : nullptr;
                for (int i = 0; i < grid_h; ++i) {
                    for (int j = 0; j < grid_w; ++j) {
                        int base = i * grid_w + j;
                        if (sum_t && sum_t[base] < conf_thresh) continue;
                        int max_c = -1;
                        float max_s = conf_thresh;
                        int off = base;
                        for (int c = 0; c < num_cls; ++c) {
                            float v = score_t[off];
                            if (v > max_s) { max_s = v; max_c = c; }
                            off += grid_len;
                        }
                        if (max_c >= 0) {
                            float dfl_in[128];
                            float box4[4];
                            int boff = base;
                            for (int k = 0; k < dfl_len * 4; ++k) {
                                dfl_in[k] = box_t[boff];
                                boff += grid_len;
                            }
                            compute_dfl(dfl_in, dfl_len, box4);
                            float x1 = (-box4[0] + j + 0.5f) * stride;
                            float y1 = (-box4[1] + i + 0.5f) * stride;
                            float x2 = (box4[2] + j + 0.5f) * stride;
                            float y2 = (box4[3] + i + 0.5f) * stride;
                            boxes.push_back(x1);
                            boxes.push_back(y1);
                            boxes.push_back(x2 - x1);
                            boxes.push_back(y2 - y1);
                            probs.push_back(max_s);
                            classes.push_back(max_c);
                        }
                    }
                }
            }
        }

        const int valid = static_cast<int>(probs.size());
        if (valid == 0) return;

        std::vector<int> order(valid);
        for (int i = 0; i < valid; ++i) order[i] = i;
        std::sort(order.begin(), order.end(), [&](int a, int b) { return probs[a] > probs[b]; });

        std::vector<bool> suppressed(valid, false);
        for (int i = 0; i < valid; ++i) {
            int idx_a = order[i];
            if (suppressed[idx_a]) continue;
            for (int j = i + 1; j < valid; ++j) {
                int idx_b = order[j];
                if (suppressed[idx_b] || classes[idx_a] != classes[idx_b]) continue;
                float iou = calc_iou(boxes[idx_a * 4], boxes[idx_a * 4 + 1], boxes[idx_a * 4 + 2], boxes[idx_a * 4 + 3],
                                     boxes[idx_b * 4], boxes[idx_b * 4 + 1], boxes[idx_b * 4 + 2], boxes[idx_b * 4 + 3]);
                if (iou > nms_thresh) suppressed[idx_b] = true;
            }
        }

        for (int i = 0; i < valid && dets.size() < 32; ++i) {
            int n = order[i];
            if (suppressed[n]) continue;
            float x1 = std::clamp((boxes[n * 4 + 0] - lb.x_pad) / lb.scale, 0.0f, static_cast<float>(lb.src_w));
            float y1 = std::clamp((boxes[n * 4 + 1] - lb.y_pad) / lb.scale, 0.0f, static_cast<float>(lb.src_h));
            float x2 = std::clamp((boxes[n * 4 + 0] + boxes[n * 4 + 2] - lb.x_pad) / lb.scale, 0.0f, static_cast<float>(lb.src_w));
            float y2 = std::clamp((boxes[n * 4 + 1] + boxes[n * 4 + 3] - lb.y_pad) / lb.scale, 0.0f, static_cast<float>(lb.src_h));
            Detection d;
            d.cls_id = classes[n];
            d.label = (d.cls_id >= 0 && d.cls_id < static_cast<int>(labels_.size())) ? labels_[d.cls_id] : "unknown";
            d.score = probs[n];
            d.x = x1 / lb.src_w;
            d.y = y1 / lb.src_h;
            d.w = std::max(0.0f, (x2 - x1) / lb.src_w);
            d.h = std::max(0.0f, (y2 - y1) / lb.src_h);
            dets.push_back(std::move(d));
        }
    }

    rknn_context ctx_ = 0;
    rknn_input_output_num io_num_{};
    rknn_tensor_attr in_attr_{};
    std::vector<rknn_tensor_attr> out_attrs_;
    rknn_tensor_mem* in_mem_[kSlots] = {nullptr, nullptr};
    int model_w_ = 640;
    int model_h_ = 640;
    int model_c_ = 3;
    bool is_quant_ = true;
    std::vector<std::string> labels_;
};

} // namespace vision
