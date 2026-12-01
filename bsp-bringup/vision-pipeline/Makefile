CROSS_COMPILE ?= aarch64-none-linux-gnu-
CXX := $(CROSS_COMPILE)g++

# Point SYSROOT to a directory containing Rockchip librga2 & librockchip-mpp headers/libs,
# and RKNN_DIR to rknpu2 (e.g. from rknn_model_zoo/3rdparty/rknpu2).
SYSROOT ?= ./sysroot
RKNN_DIR ?= ../edge-ai/rknn-model-zoo/3rdparty/rknpu2

CXXFLAGS := -O3 -std=c++17 -Wall -Wextra -Wno-unused-parameter -pthread \
            -I$(SYSROOT)/usr/include \
            -I$(RKNN_DIR)/include

LDFLAGS := -L$(SYSROOT)/usr/lib/aarch64-linux-gnu \
           -L$(RKNN_DIR)/Linux/aarch64 \
           -Wl,-rpath,'$$ORIGIN/lib:/opt/edge-ai' \
           -Wl,--allow-shlib-undefined \
           -lrga -lrockchip_mpp -lrknnrt -lpthread -lm

TARGET := rk_vision_pipeline
SRCS := src/main.cpp

all: $(TARGET)

$(TARGET): $(SRCS) src/mp4_muxer.hpp src/ring_buffer.hpp src/stream_server.hpp src/rknn_yolov8.hpp
	$(CXX) $(CXXFLAGS) -o $@ $(SRCS) $(LDFLAGS)

clean:
	rm -f $(TARGET)
