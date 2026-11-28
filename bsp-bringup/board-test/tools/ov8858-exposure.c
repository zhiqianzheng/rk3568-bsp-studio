// SPDX-License-Identifier: MIT
#include <fcntl.h>
#include <linux/videodev2.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/ioctl.h>
#include <unistd.h>

int main(int argc, char **argv)
{
	const unsigned int controls[] = {
		V4L2_CID_EXPOSURE, V4L2_CID_ANALOGUE_GAIN, V4L2_CID_VBLANK,
	};
	char *end;
	long gain = 0;
	int fd;

	if (argc < 2 || argc > 3) {
		fprintf(stderr, "Usage: %s /dev/v4l-subdevN [analogue_gain]\n", argv[0]);
		return 2;
	}
	if (argc == 3) {
		gain = strtol(argv[2], &end, 0);
		if (end == argv[2] || *end)
			return 2;
	}
	fd = open(argv[1], O_RDWR);
	if (fd < 0) {
		perror("open sensor");
		return 1;
	}
	for (unsigned int i = 0; i < sizeof(controls) / sizeof(controls[0]); i++) {
		struct v4l2_queryctrl query = { .id = controls[i] };
		struct v4l2_control control = { .id = controls[i] };

		if (ioctl(fd, VIDIOC_QUERYCTRL, &query) < 0) {
			perror("VIDIOC_QUERYCTRL");
			close(fd);
			return 1;
		}
		if (argc == 3 && control.id == V4L2_CID_ANALOGUE_GAIN) {
			if (gain < query.minimum || gain > query.maximum) {
				fprintf(stderr, "Gain outside %d–%d\n", query.minimum, query.maximum);
				close(fd);
				return 2;
			}
			control.value = gain;
			if (ioctl(fd, VIDIOC_S_CTRL, &control) < 0) {
				perror("VIDIOC_S_CTRL");
				close(fd);
				return 1;
			}
		}
		if (ioctl(fd, VIDIOC_G_CTRL, &control) < 0) {
			perror("VIDIOC_G_CTRL");
			close(fd);
			return 1;
		}
		printf("%s: %d (range %d–%d, default %d)\n", query.name,
		       control.value, query.minimum, query.maximum, query.default_value);
	}
	close(fd);
	return 0;
}
