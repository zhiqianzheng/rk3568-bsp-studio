#pragma once

#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>

namespace vision {

struct H264AccessUnit {
    std::vector<uint8_t> annexb;
    uint64_t pts_us = 0;
    bool is_idr = false;
};

struct NalUnit {
    const uint8_t* data;
    size_t size;
    uint8_t type;
};

inline std::vector<NalUnit> parse_annexb(const uint8_t* buf, size_t len) {
    std::vector<NalUnit> out;
    auto find_sc = [&](size_t pos, size_t& sc_len) -> size_t {
        for (size_t k = pos; k + 3 <= len; ++k) {
            if (buf[k] == 0 && buf[k + 1] == 0) {
                if (buf[k + 2] == 1) {
                    sc_len = 3;
                    return k;
                }
                if (k + 4 <= len && buf[k + 2] == 0 && buf[k + 3] == 1) {
                    sc_len = 4;
                    return k;
                }
            }
        }
        return len;
    };
    size_t sc_len = 0;
    size_t start = find_sc(0, sc_len);
    while (start < len) {
        size_t nal_start = start + sc_len;
        size_t next_sc_len = 0;
        size_t next = find_sc(nal_start, next_sc_len);
        if (next > nal_start) {
            uint8_t ntype = buf[nal_start] & 0x1F;
            out.push_back({buf + nal_start, next - nal_start, ntype});
        }
        start = next;
        sc_len = next_sc_len;
    }
    return out;
}

class ByteWriter {
public:
    std::vector<uint8_t> buf;

    void u8(uint8_t v) { buf.push_back(v); }
    void u16(uint16_t v) {
        buf.push_back((v >> 8) & 0xFF);
        buf.push_back(v & 0xFF);
    }
    void u24(uint32_t v) {
        buf.push_back((v >> 16) & 0xFF);
        buf.push_back((v >> 8) & 0xFF);
        buf.push_back(v & 0xFF);
    }
    void u32(uint32_t v) {
        buf.push_back((v >> 24) & 0xFF);
        buf.push_back((v >> 16) & 0xFF);
        buf.push_back((v >> 8) & 0xFF);
        buf.push_back(v & 0xFF);
    }
    void u64(uint64_t v) {
        u32(static_cast<uint32_t>(v >> 32));
        u32(static_cast<uint32_t>(v & 0xFFFFFFFFu));
    }
    void tag(const char t[4]) {
        buf.insert(buf.end(), t, t + 4);
    }
    void bytes(const void* p, size_t n) {
        const auto* b = static_cast<const uint8_t*>(p);
        buf.insert(buf.end(), b, b + n);
    }
    void zeros(size_t n) {
        buf.insert(buf.end(), n, 0);
    }
    size_t begin_box(const char t[4]) {
        size_t pos = buf.size();
        u32(0);
        tag(t);
        return pos;
    }
    void end_box(size_t pos) {
        uint32_t sz = static_cast<uint32_t>(buf.size() - pos);
        buf[pos + 0] = (sz >> 24) & 0xFF;
        buf[pos + 1] = (sz >> 16) & 0xFF;
        buf[pos + 2] = (sz >> 8) & 0xFF;
        buf[pos + 3] = sz & 0xFF;
    }
};

inline void write_avcc_box(ByteWriter& w, const std::vector<uint8_t>& sps, const std::vector<uint8_t>& pps) {
    size_t b = w.begin_box("avcC");
    uint8_t profile = sps.size() >= 4 ? sps[1] : 0x64;
    uint8_t compat  = sps.size() >= 4 ? sps[2] : 0x00;
    uint8_t level   = sps.size() >= 4 ? sps[3] : 0x1F;
    w.u8(1);       // configurationVersion
    w.u8(profile); // AVCProfileIndication
    w.u8(compat);  // profile_compatibility
    w.u8(level);   // AVCLevelIndication
    w.u8(0xFF);    // lengthSizeMinusOne = 3 (4-byte NAL length)
    w.u8(0xE1);    // numOfSequenceParameterSets = 1
    w.u16(static_cast<uint16_t>(sps.size()));
    w.bytes(sps.data(), sps.size());
    w.u8(1);       // numOfPictureParameterSets = 1
    w.u16(static_cast<uint16_t>(pps.size()));
    w.bytes(pps.data(), pps.size());
    w.end_box(b);
}

inline void write_avc1_stsd(ByteWriter& w, uint16_t width, uint16_t height,
                            const std::vector<uint8_t>& sps, const std::vector<uint8_t>& pps) {
    size_t stsd = w.begin_box("stsd");
    w.u32(0); // version+flags
    w.u32(1); // entry_count
    size_t avc1 = w.begin_box("avc1");
    w.zeros(6);
    w.u16(1); // data_reference_index
    w.zeros(16);
    w.u16(width);
    w.u16(height);
    w.u32(0x00480000); // horizresolution 72 dpi
    w.u32(0x00480000); // vertresolution 72 dpi
    w.u32(0);
    w.u16(1); // frame_count
    w.zeros(32); // compressorname
    w.u16(0x0018); // depth
    w.u16(0xFFFF); // pre_defined
    write_avcc_box(w, sps, pps);
    w.end_box(avc1);
    w.end_box(stsd);
}

inline std::vector<uint8_t> annexb_to_avcc_sample(const uint8_t* data, size_t len, bool include_sps_pps = false) {
    auto nals = parse_annexb(data, len);
    std::vector<uint8_t> sample;
    sample.reserve(len + 16);
    for (const auto& n : nals) {
        if (!include_sps_pps && (n.type == 7 || n.type == 8 || n.type == 9)) continue;
        uint32_t sz = static_cast<uint32_t>(n.size);
        sample.push_back((sz >> 24) & 0xFF);
        sample.push_back((sz >> 16) & 0xFF);
        sample.push_back((sz >> 8) & 0xFF);
        sample.push_back(sz & 0xFF);
        sample.insert(sample.end(), n.data, n.data + n.size);
    }
    return sample;
}

// Write a complete, self-contained ISO BMFF MP4 file from H.264 access units.
inline bool write_mp4_file(const std::string& path,
                           uint16_t width, uint16_t height,
                           const std::vector<uint8_t>& fallback_sps,
                           const std::vector<uint8_t>& fallback_pps,
                           const std::vector<H264AccessUnit>& frames) {
    if (frames.empty()) return false;

    std::vector<uint8_t> sps = fallback_sps;
    std::vector<uint8_t> pps = fallback_pps;
    // Start at first IDR so playback begins cleanly without gray artifacts.
    size_t start_idx = 0;
    for (size_t i = 0; i < frames.size(); ++i) {
        auto nals = parse_annexb(frames[i].annexb.data(), frames[i].annexb.size());
        for (const auto& n : nals) {
            if (n.type == 7 && sps.empty()) sps.assign(n.data, n.data + n.size);
            if (n.type == 8 && pps.empty()) pps.assign(n.data, n.data + n.size);
        }
        if (frames[i].is_idr) {
            start_idx = i;
            break;
        }
    }
    if (sps.empty() || pps.empty()) return false;

    const uint32_t timescale = 90000;
    std::vector<std::vector<uint8_t>> samples;
    std::vector<uint32_t> durations;
    std::vector<uint32_t> sync_samples;
    samples.reserve(frames.size() - start_idx);
    durations.reserve(frames.size() - start_idx);

    uint64_t total_ticks = 0;
    for (size_t i = start_idx; i < frames.size(); ++i) {
        auto avcc = annexb_to_avcc_sample(frames[i].annexb.data(), frames[i].annexb.size(), false);
        if (avcc.empty()) continue;
        uint32_t dur = 3000; // default 30fps
        if (i + 1 < frames.size() && frames[i + 1].pts_us > frames[i].pts_us) {
            uint64_t dt = frames[i + 1].pts_us - frames[i].pts_us;
            uint64_t ticks = (dt * timescale + 500000) / 1000000;
            if (ticks >= 900 && ticks <= 90000) dur = static_cast<uint32_t>(ticks);
        } else if (!durations.empty()) {
            dur = durations.back();
        }
        samples.push_back(std::move(avcc));
        durations.push_back(dur);
        total_ticks += dur;
        if (frames[i].is_idr) {
            sync_samples.push_back(static_cast<uint32_t>(samples.size())); // 1-based
        }
    }
    if (samples.empty()) return false;

    // 1. ftyp
    ByteWriter ftyp;
    {
        size_t b = ftyp.begin_box("ftyp");
        ftyp.tag("isom");
        ftyp.u32(0x200);
        ftyp.tag("isom");
        ftyp.tag("iso2");
        ftyp.tag("avc1");
        ftyp.tag("mp41");
        ftyp.end_box(b);
    }

    // Compute mdat size and sample offsets (ftyp + 8-byte mdat header).
    uint64_t mdat_payload = 0;
    for (const auto& s : samples) mdat_payload += s.size();
    uint32_t mdat_box_size = static_cast<uint32_t>(8 + mdat_payload);
    uint32_t first_sample_offset = static_cast<uint32_t>(ftyp.buf.size() + 8);

    // 2. moov
    ByteWriter moov;
    {
        size_t mb = moov.begin_box("moov");
        // mvhd
        {
            size_t b = moov.begin_box("mvhd");
            moov.u32(0); // v0
            moov.u32(0); moov.u32(0); // creation/mod
            moov.u32(timescale);
            moov.u32(static_cast<uint32_t>(total_ticks));
            moov.u32(0x00010000); // rate 1.0
            moov.u16(0x0100);     // volume
            moov.zeros(10);
            // unity matrix
            moov.u32(0x00010000); moov.u32(0); moov.u32(0);
            moov.u32(0); moov.u32(0x00010000); moov.u32(0);
            moov.u32(0); moov.u32(0); moov.u32(0x40000000);
            moov.zeros(24);
            moov.u32(2); // next_track_ID
            moov.end_box(b);
        }
        // trak
        {
            size_t tb = moov.begin_box("trak");
            // tkhd
            {
                size_t b = moov.begin_box("tkhd");
                moov.u32(0x00000003); // enabled + in_movie
                moov.u32(0); moov.u32(0);
                moov.u32(1); // track_ID
                moov.u32(0);
                moov.u32(static_cast<uint32_t>(total_ticks));
                moov.zeros(8);
                moov.u16(0); moov.u16(0); moov.u16(0); moov.u16(0);
                moov.u32(0x00010000); moov.u32(0); moov.u32(0);
                moov.u32(0); moov.u32(0x00010000); moov.u32(0);
                moov.u32(0); moov.u32(0); moov.u32(0x40000000);
                moov.u32(static_cast<uint32_t>(width) << 16);
                moov.u32(static_cast<uint32_t>(height) << 16);
                moov.end_box(b);
            }
            // mdia
            {
                size_t mdb = moov.begin_box("mdia");
                {
                    size_t b = moov.begin_box("mdhd");
                    moov.u32(0);
                    moov.u32(0); moov.u32(0);
                    moov.u32(timescale);
                    moov.u32(static_cast<uint32_t>(total_ticks));
                    moov.u16(0x55C4); // und
                    moov.u16(0);
                    moov.end_box(b);
                }
                {
                    size_t b = moov.begin_box("hdlr");
                    moov.u32(0);
                    moov.u32(0);
                    moov.tag("vide");
                    moov.zeros(12);
                    const char* name = "RK3568 MPP H.264";
                    moov.bytes(name, std::strlen(name) + 1);
                    moov.end_box(b);
                }
                // minf
                {
                    size_t mfb = moov.begin_box("minf");
                    {
                        size_t b = moov.begin_box("vmhd");
                        moov.u32(1);
                        moov.zeros(8);
                        moov.end_box(b);
                    }
                    {
                        size_t b = moov.begin_box("dinf");
                        size_t dref = moov.begin_box("dref");
                        moov.u32(0);
                        moov.u32(1);
                        size_t url = moov.begin_box("url ");
                        moov.u32(1); // self-contained
                        moov.end_box(url);
                        moov.end_box(dref);
                        moov.end_box(b);
                    }
                    // stbl
                    {
                        size_t sb = moov.begin_box("stbl");
                        write_avc1_stsd(moov, width, height, sps, pps);
                        // stts (run-length encoded)
                        {
                            std::vector<std::pair<uint32_t, uint32_t>> rle;
                            for (uint32_t d : durations) {
                                if (!rle.empty() && rle.back().second == d) rle.back().first++;
                                else rle.push_back({1, d});
                            }
                            size_t b = moov.begin_box("stts");
                            moov.u32(0);
                            moov.u32(static_cast<uint32_t>(rle.size()));
                            for (auto& kv : rle) {
                                moov.u32(kv.first);
                                moov.u32(kv.second);
                            }
                            moov.end_box(b);
                        }
                        // stss (keyframes)
                        if (!sync_samples.empty()) {
                            size_t b = moov.begin_box("stss");
                            moov.u32(0);
                            moov.u32(static_cast<uint32_t>(sync_samples.size()));
                            for (uint32_t idx : sync_samples) moov.u32(idx);
                            moov.end_box(b);
                        }
                        // stsc (1 chunk holding all samples)
                        {
                            size_t b = moov.begin_box("stsc");
                            moov.u32(0);
                            moov.u32(1);
                            moov.u32(1);
                            moov.u32(static_cast<uint32_t>(samples.size()));
                            moov.u32(1);
                            moov.end_box(b);
                        }
                        // stsz
                        {
                            size_t b = moov.begin_box("stsz");
                            moov.u32(0);
                            moov.u32(0);
                            moov.u32(static_cast<uint32_t>(samples.size()));
                            for (const auto& s : samples) moov.u32(static_cast<uint32_t>(s.size()));
                            moov.end_box(b);
                        }
                        // stco
                        {
                            size_t b = moov.begin_box("stco");
                            moov.u32(0);
                            moov.u32(1);
                            moov.u32(first_sample_offset);
                            moov.end_box(b);
                        }
                        moov.end_box(sb);
                    }
                    moov.end_box(mfb);
                }
                moov.end_box(mdb);
            }
            moov.end_box(tb);
        }
        moov.end_box(mb);
    }

    FILE* fp = std::fopen(path.c_str(), "wb");
    if (!fp) return false;
    bool ok = true;
    ok &= std::fwrite(ftyp.buf.data(), 1, ftyp.buf.size(), fp) == ftyp.buf.size();
    uint8_t mdat_hdr[8] = {
        static_cast<uint8_t>((mdat_box_size >> 24) & 0xFF),
        static_cast<uint8_t>((mdat_box_size >> 16) & 0xFF),
        static_cast<uint8_t>((mdat_box_size >> 8) & 0xFF),
        static_cast<uint8_t>(mdat_box_size & 0xFF),
        'm', 'd', 'a', 't'
    };
    ok &= std::fwrite(mdat_hdr, 1, 8, fp) == 8;
    for (const auto& s : samples) {
        ok &= std::fwrite(s.data(), 1, s.size(), fp) == s.size();
    }
    ok &= std::fwrite(moov.buf.data(), 1, moov.buf.size(), fp) == moov.buf.size();
    std::fflush(fp);
    std::fclose(fp);
    return ok;
}

// Build fragmented MP4 (fMP4) initialization segment for MSE browser live playback.
inline std::vector<uint8_t> build_fmp4_init(uint16_t width, uint16_t height,
                                            const std::vector<uint8_t>& sps,
                                            const std::vector<uint8_t>& pps) {
    const uint32_t timescale = 90000;
    ByteWriter w;
    {
        size_t b = w.begin_box("ftyp");
        w.tag("isom");
        w.u32(0x200);
        w.tag("isom"); w.tag("iso5"); w.tag("iso6"); w.tag("mp41"); w.tag("avc1");
        w.end_box(b);
    }
    {
        size_t mb = w.begin_box("moov");
        {
            size_t b = w.begin_box("mvhd");
            w.u32(0); w.u32(0); w.u32(0);
            w.u32(timescale);
            w.u32(0);
            w.u32(0x00010000); w.u16(0x0100); w.zeros(10);
            w.u32(0x00010000); w.u32(0); w.u32(0);
            w.u32(0); w.u32(0x00010000); w.u32(0);
            w.u32(0); w.u32(0); w.u32(0x40000000);
            w.zeros(24);
            w.u32(2);
            w.end_box(b);
        }
        {
            size_t tb = w.begin_box("trak");
            {
                size_t b = w.begin_box("tkhd");
                w.u32(0x00000003);
                w.u32(0); w.u32(0);
                w.u32(1); w.u32(0); w.u32(0);
                w.zeros(8);
                w.zeros(8);
                w.u32(0x00010000); w.u32(0); w.u32(0);
                w.u32(0); w.u32(0x00010000); w.u32(0);
                w.u32(0); w.u32(0); w.u32(0x40000000);
                w.u32(static_cast<uint32_t>(width) << 16);
                w.u32(static_cast<uint32_t>(height) << 16);
                w.end_box(b);
            }
            {
                size_t mdb = w.begin_box("mdia");
                {
                    size_t b = w.begin_box("mdhd");
                    w.u32(0); w.u32(0); w.u32(0);
                    w.u32(timescale); w.u32(0);
                    w.u16(0x55C4); w.u16(0);
                    w.end_box(b);
                }
                {
                    size_t b = w.begin_box("hdlr");
                    w.u32(0); w.u32(0); w.tag("vide"); w.zeros(12);
                    const char* name = "RK3568 Live";
                    w.bytes(name, std::strlen(name) + 1);
                    w.end_box(b);
                }
                {
                    size_t mfb = w.begin_box("minf");
                    { size_t b = w.begin_box("vmhd"); w.u32(1); w.zeros(8); w.end_box(b); }
                    {
                        size_t b = w.begin_box("dinf");
                        size_t dr = w.begin_box("dref");
                        w.u32(0); w.u32(1);
                        size_t u = w.begin_box("url "); w.u32(1); w.end_box(u);
                        w.end_box(dr); w.end_box(b);
                    }
                    {
                        size_t sb = w.begin_box("stbl");
                        write_avc1_stsd(w, width, height, sps, pps);
                        { size_t b = w.begin_box("stts"); w.u32(0); w.u32(0); w.end_box(b); }
                        { size_t b = w.begin_box("stsc"); w.u32(0); w.u32(0); w.end_box(b); }
                        { size_t b = w.begin_box("stsz"); w.u32(0); w.u32(0); w.u32(0); w.end_box(b); }
                        { size_t b = w.begin_box("stco"); w.u32(0); w.u32(0); w.end_box(b); }
                        w.end_box(sb);
                    }
                    w.end_box(mfb);
                }
                w.end_box(mdb);
            }
            w.end_box(tb);
        }
        {
            size_t mvex = w.begin_box("mvex");
            size_t trex = w.begin_box("trex");
            w.u32(0);
            w.u32(1); // track_ID
            w.u32(1); // default_sample_description_index
            w.u32(3000); // default_sample_duration
            w.u32(0); // default_sample_size
            w.u32(0x01010000); // default_sample_flags
            w.end_box(trex);
            w.end_box(mvex);
        }
        w.end_box(mb);
    }
    return w.buf;
}

// Build a single-frame fMP4 media segment (moof + mdat) for ultra-low-latency streaming.
inline std::vector<uint8_t> build_fmp4_frame_segment(uint32_t seq, uint64_t decode_time_90k,
                                                     uint32_t duration_90k, bool is_idr,
                                                     const std::vector<uint8_t>& avcc_sample) {
    ByteWriter w;
    size_t moof = w.begin_box("moof");
    {
        size_t mfhd = w.begin_box("mfhd");
        w.u32(0);
        w.u32(seq);
        w.end_box(mfhd);
    }
    size_t data_offset_pos = 0;
    {
        size_t traf = w.begin_box("traf");
        {
            size_t tfhd = w.begin_box("tfhd");
            w.u32(0x020000); // default-base-is-moof
            w.u32(1);        // track_ID
            w.end_box(tfhd);
        }
        {
            size_t tfdt = w.begin_box("tfdt");
            w.u32(0x01000000); // version 1 (64-bit baseMediaDecodeTime)
            w.u64(decode_time_90k);
            w.end_box(tfdt);
        }
        {
            size_t trun = w.begin_box("trun");
            // flags: data-offset-present (0x1) | sample-duration (0x100) | sample-size (0x200) | sample-flags (0x400)
            w.u32(0x000701);
            w.u32(1); // sample_count
            data_offset_pos = w.buf.size();
            w.u32(0); // placeholder for data_offset
            w.u32(duration_90k);
            w.u32(static_cast<uint32_t>(avcc_sample.size()));
            w.u32(is_idr ? 0x02000000u : 0x01010000u);
            w.end_box(trun);
        }
        w.end_box(traf);
    }
    w.end_box(moof);

    // data_offset = moof_size + 8 (mdat header)
    uint32_t data_offset = static_cast<uint32_t>(w.buf.size() - moof + 8);
    w.buf[data_offset_pos + 0] = (data_offset >> 24) & 0xFF;
    w.buf[data_offset_pos + 1] = (data_offset >> 16) & 0xFF;
    w.buf[data_offset_pos + 2] = (data_offset >> 8) & 0xFF;
    w.buf[data_offset_pos + 3] = data_offset & 0xFF;

    size_t mdat = w.begin_box("mdat");
    w.bytes(avcc_sample.data(), avcc_sample.size());
    w.end_box(mdat);
    return w.buf;
}

} // namespace vision
