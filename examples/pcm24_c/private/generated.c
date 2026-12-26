#include "pcm24.h"

#include <inttypes.h>
#include <stdio.h>
#include <string.h>

static uint32_t checks, failures;

static void check(int ok)
{
    ++checks;
    if (!ok)
        ++failures;
}

int main(void)
{
    /* Cover every low/high pair. Use a mixed middle byte so swapping byte
       positions is visible. Compute the signed value by base-256 arithmetic. */
    for (int high = 0; high < 256; ++high) {
        for (int low = 0; low < 256; ++low) {
            int mid = (high * 17 + low * 43 + 5) % 256;
            int32_t top = high < 128 ? high : high - 256;
            int32_t expected = (top * 256 + mid) * 256 + low;
            const uint8_t wire[3] = {(uint8_t)low, (uint8_t)mid, (uint8_t)high};
            int32_t sample = INT32_MAX;
            uint8_t out[3] = {0x42, 0x42, 0x42};
            check(pcm24_decode(wire, 3, &sample) == PCM24_OK);
            check(sample == expected);
            check(pcm24_encode(expected, out, 3) == PCM24_OK);
            check(memcmp(out, wire, 3) == 0);
        }
    }
    printf("AURA %" PRIu32 " %" PRIu32 "\n", checks, failures);
    return failures ? 1 : 0;
}
