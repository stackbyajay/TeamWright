# Run only in a new temporary workspace, supplied by native.py.
probe: module.o test.o
	$(CC) $(LFLAGS) -o $@ $^

module.o: module.c
	$(CC) $(FLAGS) -c $< -o $@

test.o: test.c
	$(CC) $(FLAGS) -c $< -o $@
