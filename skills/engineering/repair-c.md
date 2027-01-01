# Repair a C17 module

Start with the public contract, header, single assigned source and public reproducer. Identify each failure before coding. Respect the header, buffer ownership, error precedence and integer ranges. Reuse the existing compiler and standard library. Avoid new dependencies unless the contract requires one.

Build in a fresh directory with warnings treated as errors. Check the signed and unsigned boundary values. Exercise ordinary inputs, short and misaligned buffers, invalid arguments, unchanged output and round trips where applicable. Account for every width and conversion. Submit only the replacement C source, assumptions and observed checks to a separate engineer. A compilation alone is not a passing verdict.
