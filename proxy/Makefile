src = $(wildcard *.c)
obj = $(src:.c=.o)
CC = gcc -pthread -Wall -Wextra
CFLAGS ?= -O2 -g
LDFLAGS = -lssl -lcrypto -pthread

proxy: $(obj)
	$(CC) -o $@ $^ $(LDFLAGS)

.PHONY: clean
clean:
	rm -f $(obj) proxy a.out
