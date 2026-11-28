// SPDX-License-Identifier: MIT
#include <errno.h>
#include <fcntl.h>
#include <linux/videodev2.h>
#include <linux/fb.h>
#include <math.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>

#define BUFFER_COUNT 4
#define FRAME_COUNT 5

struct exposure_control {
	struct v4l2_queryctrl exposure;
	struct v4l2_queryctrl gain;
	int fd;
};

static int video_ioctl(int fd, unsigned long request, void *arg)
{
	int ret;

	do {
		ret = ioctl(fd, request, arg);
	} while (ret < 0 && errno == EINTR);
	return ret;
}

#define CHECK(operation) do { \
	if ((operation) < 0) { \
		perror(#operation); \
		return 1; \
	} \
} while (0)

struct preview {
	unsigned char *pixels;
	struct fb_fix_screeninfo fixed;
	struct fb_var_screeninfo var;
	unsigned int tone[3][256];
	double white_u, white_v, white_luma;
	int auto_white_balance;
	int pipe_frames;
	unsigned int width;
	unsigned int height;
};

static int set_sensor_control(int fd, unsigned int id, int value)
{
	struct v4l2_control control = { .id = id, .value = value };

	return video_ioctl(fd, VIDIOC_S_CTRL, &control);
}

static void open_exposure_control(struct exposure_control *ae, const char *path)
{
	ae->fd = open(path, O_RDWR | O_CLOEXEC);
	ae->exposure.id = V4L2_CID_EXPOSURE;
	ae->gain.id = V4L2_CID_ANALOGUE_GAIN;
	if (ae->fd >= 0 &&
	    video_ioctl(ae->fd, VIDIOC_QUERYCTRL, &ae->exposure) == 0 &&
	    video_ioctl(ae->fd, VIDIOC_QUERYCTRL, &ae->gain) == 0)
		return;

	fprintf(stderr, "Camera exposure control unavailable on %s\n", path);
	if (ae->fd >= 0)
		close(ae->fd);
	ae->fd = -1;
}

static void update_exposure(struct exposure_control *ae,
			    const struct v4l2_pix_format_mplane *fmt,
			    const unsigned char *data)
{
	struct v4l2_control exposure = { .id = V4L2_CID_EXPOSURE };
	struct v4l2_control gain = { .id = V4L2_CID_ANALOGUE_GAIN };
	unsigned int histogram[256] = {0};
	unsigned int stride = fmt->plane_fmt[0].bytesperline;
	unsigned int count = 0, cumulative = 0, luma = 0;
	double factor, sensitivity;
	int next_exposure, next_gain;

	for (unsigned int y = 0; y < fmt->height; y += 16) {
		for (unsigned int x = 0; x < fmt->width; x += 16) {
			histogram[data[(size_t)y * stride + x]]++;
			count++;
		}
	}
	/* Meter the brighter part of the image without following a few highlights. */
	while (luma < 255 && (cumulative += histogram[luma]) < count * 85 / 100)
		luma++;
	if (luma >= 112 && luma <= 144)
		return;
	if (video_ioctl(ae->fd, VIDIOC_G_CTRL, &exposure) < 0 ||
	    video_ioctl(ae->fd, VIDIOC_G_CTRL, &gain) < 0)
		return;

	factor = fmax(0.67, fmin(1.6, 128.0 / fmax(luma, 1)));
	sensitivity = exposure.value * (double)gain.value * factor;
	next_exposure = fmax(ae->exposure.minimum,
			     fmin(ae->exposure.maximum, sensitivity / ae->gain.minimum));
	next_gain = fmax(ae->gain.minimum,
			 fmin(ae->gain.maximum, sensitivity / next_exposure));

	if (next_gain != gain.value &&
	    set_sensor_control(ae->fd, gain.id, next_gain) < 0)
		goto failed;
	if (next_exposure != exposure.value &&
	    set_sensor_control(ae->fd, exposure.id, next_exposure) < 0)
		goto failed;
	if (next_gain != gain.value || next_exposure != exposure.value)
		fprintf(stderr, "Camera AE: luma p85=%u, exposure=%d, gain=%d\n",
			luma, next_exposure, next_gain);
	return;

failed:
	perror("Camera exposure control");
	close(ae->fd);
	ae->fd = -1;
}

static int open_preview(struct preview *preview, const char *path,
			const struct v4l2_pix_format_mplane *fmt)
{
	struct fb_var_screeninfo *var = &preview->var;
	struct fb_fix_screeninfo *fixed = &preview->fixed;
	int fd = -1;

	preview->pipe_frames = !strcmp(path, "-");
	if (preview->pipe_frames) {
		fixed->type = FB_TYPE_PACKED_PIXELS;
		fixed->visual = FB_VISUAL_TRUECOLOR;
		fixed->line_length = 640 * 4;
		fixed->smem_len = fixed->line_length * 480;
		var->xres = 640;
		var->yres = 480;
		var->bits_per_pixel = 32;
		var->red = (struct fb_bitfield){ .offset = 16, .length = 8 };
		var->green = (struct fb_bitfield){ .offset = 8, .length = 8 };
		var->blue = (struct fb_bitfield){ .offset = 0, .length = 8 };
		/* QImage::Format_RGB32 expects opaque 0xffRRGGBB pixels. */
		var->transp = (struct fb_bitfield){ .offset = 24, .length = 8 };
	} else {
		fd = open(path, O_RDWR);
		CHECK(fd);
		CHECK(ioctl(fd, FBIOGET_FSCREENINFO, fixed));
		CHECK(ioctl(fd, FBIOGET_VSCREENINFO, var));
	}

	if (fmt->pixelformat != V4L2_PIX_FMT_NV12 || fmt->num_planes != 1 ||
	    !fmt->width || !fmt->height || ((fmt->width | fmt->height) & 1) ||
	    fmt->plane_fmt[0].bytesperline < fmt->width ||
	    fixed->type != FB_TYPE_PACKED_PIXELS ||
	    fixed->visual != FB_VISUAL_TRUECOLOR || var->bits_per_pixel != 32 ||
	    !var->xres || !var->yres || var->red.length != 8 ||
	    var->green.length != 8 || var->blue.length != 8 ||
	    var->red.offset > 24 || var->green.offset > 24 ||
	    var->blue.offset > 24 ||
	    ((uint64_t)var->xoffset + var->xres) * 4 > fixed->line_length ||
	    ((uint64_t)var->yoffset + var->yres) * fixed->line_length >
		    fixed->smem_len) {
		fprintf(stderr, "Preview needs NV12 and a 32-bit RGB framebuffer\n");
		return 1;
	}

	preview->width = var->xres;
	preview->height = (uint64_t)var->xres * fmt->height / fmt->width;
	if (preview->height > var->yres) {
		preview->height = var->yres;
		preview->width = (uint64_t)var->yres * fmt->width / fmt->height;
	}

	if (preview->pipe_frames) {
		preview->pixels = mmap(NULL, fixed->smem_len, PROT_READ | PROT_WRITE,
				       MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
	} else {
		preview->pixels = mmap(NULL, fixed->smem_len, PROT_READ | PROT_WRITE,
				       MAP_SHARED, fd, 0);
		close(fd);
	}
	if (preview->pixels == MAP_FAILED) {
		perror("mmap framebuffer");
		return 1;
	}
	for (unsigned int y = 0; y < var->yres; y++)
		memset(preview->pixels + ((size_t)var->yoffset + y) *
		       fixed->line_length + 4 * (size_t)var->xoffset,
		       0, 4 * (size_t)var->xres);

	const char *gamma_setting = getenv("PREVIEW_GAMMA");
	const char *blue_setting = getenv("PREVIEW_BLUE_GAIN");
	double gamma = gamma_setting ? atof(gamma_setting) : 1.0;
	double blue_gain = blue_setting ? atof(blue_setting) : 1.0;

	if (!(gamma >= 0.5 && gamma <= 2.0 && blue_gain >= 0.5 && blue_gain <= 2.0)) {
		fprintf(stderr, "Preview gamma and blue gain must be between 0.5 and 2\n");
		return 1;
	}
	for (unsigned int i = 0; i < 256; i++) {
		double value = 255.0 * pow(i / 255.0, gamma);

		preview->tone[0][i] = (unsigned int)(value + 0.5);
		preview->tone[1][i] = preview->tone[0][i];
		preview->tone[2][i] = (unsigned int)fmin(value * blue_gain + 0.5, 255.0);
	}
	fprintf(stderr, "Tone settings: gamma %.2f, blue gain %.2f\n", gamma, blue_gain);
	fprintf(stderr, "Preview: %ux%u on %ux%u\n", preview->width, preview->height,
	       var->xres, var->yres);
	return 0;
}

static unsigned int clamp_byte(int value)
{
	if (value < 0)
		return 0;
	if (value > 255)
		return 255;
	return value;
}

static void update_white_balance(struct preview *preview,
				 const struct v4l2_pix_format_mplane *fmt,
				 const unsigned char *data)
{
	const unsigned int stride = fmt->plane_fmt[0].bytesperline;
	const unsigned char *chroma = data + (size_t)stride * fmt->height;
	unsigned int candidates = 0, samples = 0;
	int sum_u = 0, sum_v = 0;
	unsigned int sum_luma = 0;

	/* Use bright, moderately neutral patches, excluding shadows and clipping. */
	for (unsigned int y = 0; y < fmt->height; y += 16) {
		for (unsigned int x = 0; x < fmt->width; x += 16) {
			unsigned int luma = data[(size_t)y * stride + x];
			const unsigned char *uv = chroma + (size_t)(y / 2) * stride + x;
			int u = uv[0] - 128, v = uv[1] - 128;

			samples++;
			if (luma < 105 || luma > 220 || abs(u) > 36 || abs(v) > 36)
				continue;
			sum_u += u;
			sum_v += v;
			sum_luma += luma;
			candidates++;
		}
	}
	if (candidates < 64 || candidates * 20 < samples)
		return;

	double target_u = fmax(-24.0, fmin(24.0, -(double)sum_u / candidates));
	double target_v = fmax(-24.0, fmin(24.0, -(double)sum_v / candidates));
	int old_u = (int)lround(preview->white_u);
	int old_v = (int)lround(preview->white_v);

	preview->white_u += (target_u - preview->white_u) * 0.25;
	preview->white_v += (target_v - preview->white_v) * 0.25;
	double reference = (double)sum_luma / candidates;
	preview->white_luma = preview->white_luma > 0 ?
		preview->white_luma + (reference - preview->white_luma) * 0.25 :
		reference;
	if (abs((int)lround(preview->white_u) - old_u) >= 2 ||
	    abs((int)lround(preview->white_v) - old_v) >= 2)
		fprintf(stderr, "Camera white balance: U=%+.1f V=%+.1f (%u samples)\n",
			preview->white_u, preview->white_v, candidates);
}

static void display_frame(const struct preview *preview,
			  const struct v4l2_pix_format_mplane *fmt,
			  const unsigned char *data)
{
	const struct fb_var_screeninfo *var = &preview->var;
	unsigned int stride = fmt->plane_fmt[0].bytesperline;
	unsigned int left = var->xoffset + (var->xres - preview->width) / 2;
	unsigned int top = var->yoffset + (var->yres - preview->height) / 2;
	const unsigned char *chroma = data + (size_t)stride * fmt->height;
	unsigned int encoding = fmt->ycbcr_enc ? fmt->ycbcr_enc :
		V4L2_MAP_YCBCR_ENC_DEFAULT(fmt->colorspace);
	unsigned int quantization = fmt->quantization ? fmt->quantization :
		V4L2_MAP_QUANTIZATION_DEFAULT(0, fmt->colorspace, encoding);
	int full = quantization == V4L2_QUANTIZATION_FULL_RANGE;
	int rec709 = encoding == V4L2_YCBCR_ENC_709;
	int y_scale = full ? 256 : 298;
	int y_offset = full ? 0 : 16;
	int r_v = rec709 ? (full ? 403 : 459) : (full ? 359 : 409);
	int g_u = rec709 ? (full ? 48 : 55) : (full ? 88 : 100);
	int g_v = rec709 ? (full ? 120 : 136) : (full ? 183 : 208);
	int b_u = rec709 ? (full ? 475 : 541) : (full ? 454 : 516);
	int correction_u[256], correction_v[256];
	double reference = fmax(preview->white_luma - y_offset, 1);

	for (unsigned int y = 0; y < 256; y++) {
		double weight = fmax(0, fmin(1.15, ((int)y - y_offset) / reference));
		correction_u[y] = (int)lround(preview->white_u * weight);
		correction_v[y] = (int)lround(preview->white_v * weight);
	}

	for (unsigned int y = 0; y < preview->height; y++) {
		unsigned int sy = (uint64_t)y * fmt->height / preview->height;
		const unsigned char *luma_row = data + (size_t)sy * stride;
		const unsigned char *uv_row = chroma + (size_t)(sy / 2) * stride;
		unsigned char *row = preview->pixels + ((size_t)top + y) *
				     preview->fixed.line_length + 4 * (size_t)left;

		for (unsigned int x = 0; x < preview->width; x++) {
			unsigned int sx = (uint64_t)x * fmt->width / preview->width;
			unsigned int sample = luma_row[sx];
			int luma = y_scale * ((int)sample - y_offset);
			int u = uv_row[sx & ~1U] - 128;
			int v = uv_row[(sx & ~1U) + 1] - 128;
			u += correction_u[sample];
			v += correction_v[sample];
			uint32_t pixel =
				(preview->tone[0][clamp_byte((luma + r_v * v + 128) >> 8)] << var->red.offset) |
				(preview->tone[1][clamp_byte((luma - g_u * u - g_v * v + 128) >> 8)] << var->green.offset) |
				(preview->tone[2][clamp_byte((luma + b_u * u + 128) >> 8)] << var->blue.offset);

			if (var->transp.length == 8 && var->transp.offset <= 24)
				pixel |= UINT32_C(255) << var->transp.offset;
			memcpy(row + 4 * (size_t)x, &pixel, sizeof(pixel));
		}
	}
}

int main(int argc, char **argv)
{
	struct v4l2_capability capability = {0};
	struct v4l2_format format = {0};
	struct v4l2_requestbuffers request = {0};
	void *mapped[BUFFER_COUNT] = {0};
	size_t mapped_length[BUFFER_COUNT] = {0};
	struct preview preview = {0};
	struct exposure_control ae = { .fd = -1 };
	int fd;

	setvbuf(stdout, NULL, _IOLBF, 0);
	if (argc < 2 || argc > 4) {
		fprintf(stderr, "Usage: %s /dev/videoN [/dev/fbN|- [/dev/v4l-subdevN]]\n", argv[0]);
		return 2;
	}
	fd = open(argv[1], O_RDWR | O_NONBLOCK);
	CHECK(fd);
	CHECK(video_ioctl(fd, VIDIOC_QUERYCAP, &capability));
	format.type = V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE;
	CHECK(video_ioctl(fd, VIDIOC_G_FMT, &format));
	fprintf(stderr, "%s: %ux%u %.4s, %u planes\n", capability.card,
	       format.fmt.pix_mp.width, format.fmt.pix_mp.height,
	       (const char *)&format.fmt.pix_mp.pixelformat,
	       format.fmt.pix_mp.num_planes);

	if (argc >= 3 && open_preview(&preview, argv[2], &format.fmt.pix_mp))
		return 1;
	if (argc == 4)
		open_exposure_control(&ae, argv[3]);
	const char *white_balance = getenv("PREVIEW_AUTO_WB");
	preview.auto_white_balance = white_balance && !strcmp(white_balance, "1");

	request.count = BUFFER_COUNT;
	request.type = format.type;
	request.memory = V4L2_MEMORY_MMAP;
	CHECK(video_ioctl(fd, VIDIOC_REQBUFS, &request));
	if (request.count < 2 || request.count > BUFFER_COUNT) {
		fprintf(stderr, "Unexpected buffer count %u\n", request.count);
		return 1;
	}

	for (unsigned int i = 0; i < request.count; i++) {
		struct v4l2_plane planes[VIDEO_MAX_PLANES] = {0};
		struct v4l2_buffer buffer = {
			.type = format.type, .memory = request.memory,
			.index = i, .length = VIDEO_MAX_PLANES, .m.planes = planes,
		};

		CHECK(video_ioctl(fd, VIDIOC_QUERYBUF, &buffer));
		mapped_length[i] = planes[0].length;
		mapped[i] = mmap(NULL, mapped_length[i], PROT_READ | PROT_WRITE,
				 MAP_SHARED, fd, planes[0].m.mem_offset);
		if (mapped[i] == MAP_FAILED) {
			perror("mmap");
			return 1;
		}
		CHECK(video_ioctl(fd, VIDIOC_QBUF, &buffer));
	}

	CHECK(video_ioctl(fd, VIDIOC_STREAMON, &format.type));
	for (unsigned int i = 0; preview.pixels || i < FRAME_COUNT; i++) {
		struct pollfd ready = { .fd = fd, .events = POLLIN };
		struct v4l2_plane planes[VIDEO_MAX_PLANES] = {0};
		struct v4l2_buffer buffer = {
			.type = format.type, .memory = request.memory,
			.length = VIDEO_MAX_PLANES, .m.planes = planes,
		};
		unsigned long checksum = 0;
		int ret = poll(&ready, 1, 2500);

		CHECK(ret);
		if (!ret) {
			fprintf(stderr, "Timed out waiting for frame %u\n", i);
			return 1;
		}
		CHECK(video_ioctl(fd, VIDIOC_DQBUF, &buffer));
		if ((buffer.flags & V4L2_BUF_FLAG_ERROR) ||
		    buffer.index >= request.count ||
		    planes[0].bytesused > mapped_length[buffer.index] ||
		    planes[0].bytesused <= planes[0].data_offset) {
			fprintf(stderr, "Invalid frame %u\n", buffer.sequence);
			return 1;
		}
		const unsigned char *data = mapped[buffer.index];

		if (preview.pixels) {
			const struct v4l2_pix_format_mplane *fmt = &format.fmt.pix_mp;
			size_t min_bytes = (size_t)fmt->plane_fmt[0].bytesperline *
					   fmt->height * 3 / 2;

			if (planes[0].bytesused - planes[0].data_offset < min_bytes) {
				fprintf(stderr, "Short NV12 frame %u\n", buffer.sequence);
				return 1;
			}
			if (ae.fd >= 0 && i % 5 == 2)
				update_exposure(&ae, fmt, data + planes[0].data_offset);
			if (preview.auto_white_balance && i % 8 == 4)
				update_white_balance(&preview, fmt,
						     data + planes[0].data_offset);
			display_frame(&preview, fmt, data + planes[0].data_offset);
			if (preview.pipe_frames) {
				if (fwrite(preview.pixels, preview.fixed.smem_len, 1, stdout) != 1 ||
				    fflush(stdout) == EOF)
					return 1;
			} else if (i < 2 || i % 30 == 0) {
				printf("Displayed frame %u\n", buffer.sequence);
			}
		} else {
			for (unsigned int j = planes[0].data_offset;
			     j < planes[0].bytesused; j += 257)
				checksum = (checksum * 33) ^ data[j];
			printf("frame %u: %u bytes, sampled checksum %08lx\n",
			       buffer.sequence, planes[0].bytesused, checksum);
		}
		CHECK(video_ioctl(fd, VIDIOC_QBUF, &buffer));
	}

	CHECK(video_ioctl(fd, VIDIOC_STREAMOFF, &format.type));
	if (ae.fd >= 0)
		close(ae.fd);
	close(fd);
	return 0;
}
