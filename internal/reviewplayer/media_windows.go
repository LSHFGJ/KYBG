package reviewplayer

import (
	"errors"
	"runtime"
	"unsafe"

	"golang.org/x/sys/windows"
)

func (s *session) openMedia(path string) error {
	path16, err := windows.UTF16PtrFromString(path)
	if err != nil {
		return errors.New("invalid local video path")
	}
	if err := createPlayer.Find(); err != nil {
		return errors.New("windows media playback is unavailable")
	}
	hr, _, _ := createPlayer.Call(0, 0, 0, uintptr(unsafe.Pointer(&s.callback)), s.hwnd, uintptr(unsafe.Pointer(&s.player)))
	if err := hresult("create media player", hr); err != nil {
		return err
	}
	var item *nativeObject
	hr = method(s.player, 14, uintptr(unsafe.Pointer(path16)), 1, 0, uintptr(unsafe.Pointer(&item)))
	runtime.KeepAlive(path16)
	runtime.KeepAlive(&item)
	if err := hresult("open local video", hr); err != nil {
		return err
	}
	if item == nil {
		return errors.New("open local video failed")
	}
	defer method(item, 2)
	if err := s.validateDuration(item); err != nil {
		return err
	}
	hr = method(s.player, 16, uintptr(unsafe.Pointer(item)))
	runtime.KeepAlive(item)
	return hresult("set media item", hr)
}

func (s *session) validateDuration(item *nativeObject) error {
	var duration variant
	hr := method(item, 13, uintptr(unsafe.Pointer(&zeroGUID)), uintptr(unsafe.Pointer(&duration)))
	runtime.KeepAlive(&duration)
	if err := hresult("read video duration", hr); err != nil {
		return err
	}
	defer func() { _, _, _ = propVariantClear.Call(uintptr(unsafe.Pointer(&duration))) }()
	if duration.kind != 20 && duration.kind != 21 {
		return errors.New("video duration is unavailable")
	}
	ticks := *(*int64)(unsafe.Pointer(&duration.value[0]))
	if ticks <= 0 || s.offset >= ticks {
		return errors.New("playback offset is outside the video")
	}
	return nil
}

func (s *session) seek() error {
	position := variant{kind: 20}
	*(*int64)(unsafe.Pointer(&position.value[0])) = s.offset
	hr := method(s.player, 7, uintptr(unsafe.Pointer(&zeroGUID)), uintptr(unsafe.Pointer(&position)))
	runtime.KeepAlive(&position)
	return hresult("seek video", hr)
}

func (s *session) position() (int64, error) {
	var value variant
	hr := method(s.player, 8, uintptr(unsafe.Pointer(&zeroGUID)), uintptr(unsafe.Pointer(&value)))
	runtime.KeepAlive(&value)
	if err := hresult("read video position", hr); err != nil {
		return 0, err
	}
	defer func() { _, _, _ = propVariantClear.Call(uintptr(unsafe.Pointer(&value))) }()
	if value.kind != 20 && value.kind != 21 {
		return 0, errors.New("video position is unavailable")
	}
	return *(*int64)(unsafe.Pointer(&value.value[0])), nil
}

func (s *session) seekCompleted() error {
	position, err := s.position()
	if err != nil {
		return err
	}
	status, err := seekStatus(s.offset, position)
	if err == nil && s.onSeek != nil {
		s.onSeek(status)
	}
	return err
}

func queryInterface(this *callback, iid *windows.GUID, out **callback) uintptr {
	if out == nil || iid == nil {
		return 0x80004003
	}
	*out = nil
	id := *iid
	if id != iidUnknown && id != iidCallback {
		return 0x80004002
	}
	*out = this
	addRef(this)
	return 0
}
func addRef(this *callback) uintptr {
	return uintptr(this.refs.Add(1))
}
func release(this *callback) uintptr {
	return uintptr(this.refs.Add(^uint32(0)))
}
func onEvent(_ *callback, event *eventHeader) uintptr {
	if active == nil || event == nil {
		return 0
	}
	s := active
	s.handleEvent(event)
	return 0
}

func (s *session) handleEvent(event *eventHeader) {
	if event.result < 0 {
		s.fail(hresult("media playback", uintptr(uint32(event.result))))
		return
	}
	completed, err := completedSeek(event.kind, event.result)
	if err != nil {
		s.fail(err)
		return
	}
	if completed {
		if err := s.seekCompleted(); err != nil {
			s.fail(err)
		}
		return
	}
	switch event.kind {
	case 6:
		if err := s.seek(); err != nil {
			s.fail(err)
			return
		}
		if err := hresult("start playback", method(s.player, 3)); err != nil {
			s.fail(err)
		}
	case 10:
		s.fail(errors.New("media playback failed"))
	}
}
