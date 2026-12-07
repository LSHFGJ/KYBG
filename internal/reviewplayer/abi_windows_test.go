package reviewplayer

import (
	"testing"
	"unsafe"
)

func TestWindowsABI(t *testing.T) {
	var value variant
	if got := unsafe.Offsetof(value.value); got != 8 {
		t.Fatalf("PROPVARIANT union offset = %d, want 8", got)
	}
	if got, want := unsafe.Sizeof(value), uintptr(8+2*unsafe.Sizeof(uintptr(0))); got != want {
		t.Fatalf("PROPVARIANT size = %d, want %d", got, want)
	}
	var event eventHeader
	if got := unsafe.Offsetof(event.result); got != 4 {
		t.Fatalf("event HRESULT offset = %d, want 4", got)
	}
}
