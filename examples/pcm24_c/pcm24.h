#ifndef AURA_PCM24_H
#define AURA_PCM24_H

#include <stddef.h>
#include <stdint.h>

enum pcm24_result {
    PCM24_OK = 0,
    PCM24_NULL = -1,
    PCM24_SHORT = -2,
    PCM24_RANGE = -3
};

int pcm24_decode(const uint8_t *src, size_t available, int32_t *sample);
int pcm24_encode(int32_t sample, uint8_t *dst, size_t available);

#endif
