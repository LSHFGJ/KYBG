package pubgapi

import (
	"bufio"
	"compress/gzip"
	"context"
	"errors"
	"io"
)

const wireOverheadBytes int64 = 64 << 10

var errWireTooLarge = errors.New("wire limit exceeded")

type boundedReader struct {
	r         io.Reader
	remaining int64
	exceeded  bool
}

func (b *boundedReader) Read(p []byte) (int, error) {
	if b.remaining <= 0 {
		var probe [1]byte
		n, err := b.r.Read(probe[:])
		if n > 0 {
			b.exceeded = true
			return 0, errWireTooLarge
		}
		return 0, err
	}
	if int64(len(p)) > b.remaining {
		p = p[:int(b.remaining)]
	}
	n, err := b.r.Read(p)
	b.remaining -= int64(n)
	return n, err
}

func copyDecodedStream(ctx context.Context, body io.Reader, maxBytes int64, output io.Writer) error {
	wire := &boundedReader{r: body, remaining: maxBytes + wireOverheadBytes}
	br := bufio.NewReaderSize(wire, 32*1024)
	magic, peekErr := br.Peek(2)
	if len(magic) == 0 && errors.Is(peekErr, io.EOF) {
		return ErrInvalidResponse
	}
	if peekErr != nil && !errors.Is(peekErr, io.EOF) {
		return classifyStreamError(ctx, wire, peekErr, false)
	}

	reader, cleanup, isGzip, err := openTelemetryReader(br, magic)
	if err != nil {
		return classifyStreamError(ctx, wire, err, true)
	}
	defer cleanup()

	written, err := io.Copy(&checkedWriter{w: output}, io.LimitReader(reader, maxBytes))
	if err != nil {
		return classifyStreamError(ctx, wire, err, isGzip)
	}
	return verifyStreamComplete(ctx, wire, reader, written, isGzip)
}

func openTelemetryReader(br *bufio.Reader, magic []byte) (io.Reader, func(), bool, error) {
	if len(magic) == 2 && magic[0] == 0x1f && magic[1] == 0x8b {
		gz, err := gzip.NewReader(br)
		if err != nil {
			return nil, func() {}, true, err
		}
		return gz, func() { _ = gz.Close() }, true, nil
	}
	return br, func() {}, false, nil
}

func verifyStreamComplete(ctx context.Context, wire *boundedReader, reader io.Reader, written int64, isGzip bool) error {
	var extra [1]byte
	n, err := reader.Read(extra[:])
	if n > 0 {
		return ErrResponseTooLarge
	}
	if err != nil && !errors.Is(err, io.EOF) {
		return classifyStreamError(ctx, wire, err, isGzip)
	}
	if written == 0 {
		return ErrInvalidResponse
	}
	return nil
}

func classifyStreamError(ctx context.Context, wire *boundedReader, err error, isGzip bool) error {
	if wire.exceeded || errors.Is(err, errWireTooLarge) {
		return ErrResponseTooLarge
	}
	if ctxErr := ctx.Err(); ctxErr != nil {
		return ctxErr
	}
	var writeErr *writerError
	if errors.As(err, &writeErr) {
		return ErrWriteFailed
	}
	if isGzip {
		return sanitizeHTTPError(ctx, err, ErrInvalidResponse)
	}
	return sanitizeHTTPError(ctx, err, ErrRequestFailed)
}
