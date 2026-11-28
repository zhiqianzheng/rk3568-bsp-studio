// SPDX-License-Identifier: MIT
#include <fcntl.h>
#include <linux/fb.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>

static uint32_t channel(unsigned int on, struct fb_bitfield field)
{
	if (!on || !field.length)
		return 0;
	return ((UINT32_C(1) << field.length) - 1) << field.offset;
}

int main(int argc, char **argv)
{
	static const unsigned int bars[] = { 7, 6, 5, 4, 3, 2, 1, 0 };
	struct fb_fix_screeninfo fixed;
	struct fb_var_screeninfo var;
	unsigned char *fb;
	unsigned int bytes;
	int fd = open(argc > 1 ? argv[1] : "/dev/fb0", O_RDWR);

	if (fd < 0 || ioctl(fd, FBIOGET_FSCREENINFO, &fixed) < 0 ||
	    ioctl(fd, FBIOGET_VSCREENINFO, &var) < 0) {
		perror("open/query framebuffer");
		return 1;
	}
	bytes = var.bits_per_pixel / 8;
	if (fixed.type != FB_TYPE_PACKED_PIXELS ||
	    fixed.visual != FB_VISUAL_TRUECOLOR ||
	    (bytes != 2 && bytes != 3 && bytes != 4) ||
	    var.red.length > 16 || var.green.length > 16 ||
	    var.blue.length > 16 || var.transp.length > 16 ||
	    !var.xres || !var.yres ||
	    ((uint64_t)var.xoffset + var.xres) * bytes > fixed.line_length ||
	    ((uint64_t)var.yoffset + var.yres) * fixed.line_length > fixed.smem_len) {
		fprintf(stderr, "Unsupported framebuffer layout\n");
		return 1;
	}
	fb = mmap(NULL, fixed.smem_len, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
	if (fb == MAP_FAILED) {
		perror("mmap framebuffer");
		return 1;
	}
	for (unsigned int y = 0; y < var.yres; y++) {
		unsigned char *row = fb + ((size_t)var.yoffset + y) * fixed.line_length;

		for (unsigned int x = 0; x < var.xres; x++) {
			unsigned int rgb = bars[(uint64_t)x * 8 / var.xres];
			uint32_t pixel = channel(rgb & 4, var.red) |
					 channel(rgb & 2, var.green) |
					 channel(rgb & 1, var.blue) |
					 channel(1, var.transp);

			memcpy(row + ((size_t)var.xoffset + x) * bytes, &pixel, bytes);
		}
	}
	printf("Drew eight color bars into %ux%u %u bpp\n",
	       var.xres, var.yres, var.bits_per_pixel);
	munmap(fb, fixed.smem_len);
	close(fd);
	return 0;
}
