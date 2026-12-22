package map3d

import (
	"errors"
	"testing"
)

func TestHandleLifetime(t *testing.T) {
	h := &handle{ptr: 123}
	count := 0
	closeHandle := func(ptr uintptr) {
		count++
		if ptr != 123 {
			t.Errorf("unexpected pointer %d", ptr)
		}
	}
	if err := h.use(func(p uintptr) error { return ErrBudget }); !errors.Is(err, ErrBudget) {
		t.Fatal(err)
	}
	h.close(closeHandle)
	h.close(closeHandle)
	if count != 1 {
		t.Fatal("handle must close once")
	}
	if err := h.use(func(p uintptr) error { return nil }); !errors.Is(err, ErrInvalid) {
		t.Fatal("called after close")
	}
}

func TestHandleCloseDuringBorrow(t *testing.T) {
	h := &handle{ptr: 123}
	start, release := make(chan struct{}), make(chan struct{})
	done := make(chan error, 1)
	go func() {
		done <- h.use(func(p uintptr) error {
			close(start)
			<-release
			return nil
		})
	}()
	<-start
	closed := make(chan struct{})
	go h.close(func(uintptr) { close(closed) })
	select {
	case <-closed:
		t.Fatal("released a borrowed handle")
	default:
	}
	close(release)
	if err := <-done; err != nil {
		t.Fatal(err)
	}
	<-closed
}

func TestHandleConcurrentUse(t *testing.T) {
	h := &handle{ptr: 123}
	entered := make(chan struct{}, 2)
	release := make(chan struct{})
	done := make(chan error, 2)
	for range 2 {
		go func() {
			done <- h.use(func(uintptr) error {
				entered <- struct{}{}
				<-release
				return nil
			})
		}()
	}
	<-entered
	<-entered
	close(release)
	for range 2 {
		if err := <-done; err != nil {
			t.Fatal(err)
		}
	}
}
