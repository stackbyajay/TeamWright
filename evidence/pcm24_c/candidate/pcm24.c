#include "pcm24.h"

int pcm24_decode(const uint8_t *src, size_t available, int32_t *sample)
{
    if (!src || !sample)
        return PCM24_NULL;
    if (available < 3)
        return PCM24_SHORT;

    int32_t value = (int32_t)((uint32_t)src[0] |
                              ((uint32_t)src[1] << 8) |
                              ((uint32_t)src[2] << 16));
    /* The packed value fits in int32_t. Subtract 2^24 when bit 23 is set. */
    if (value >= 8388608)
        value -= 16777216;
    *sample = value;
    return PCM24_OK;
}

int pcm24_encode(int32_t sample, uint8_t *dst, size_t available)
{
    if (!dst)
        return PCM24_NULL;
    if (available < 3)
        return PCM24_SHORT;
    if (sample < -8388608 || sample > 8388607)
        return PCM24_RANGE;

    uint32_t word = (uint32_t)sample;
    dst[0] = (uint8_t)word;
    dst[1] = (uint8_t)(word >> 8);
    dst[2] = (uint8_t)(word >> 16);
    return PCM24_OK;
}
