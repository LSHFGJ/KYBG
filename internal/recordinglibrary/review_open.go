package recordinglibrary

import "io"

// LockRecording validates the published, currently owned recording for id and
// returns a handle that keeps the validated file open for playback.
//
// On Windows, the file is opened with FILE_SHARE_READ only so modification,
// deletion, and rename are denied by the OS until Close is called. On Unix and
// other non-Windows systems, POSIX has no mandatory open-file share mode to
// block external unlink/rename/writes; instead, it holds an open O_NOFOLLOW
// read-only descriptor with an advisory shared flock and verifies immutable
// file identity before returning.
func (l *Library) LockRecording(id string) (Recording, io.Closer, error) {
	if l == nil {
		return Recording{}, nil, ErrLibraryClosed
	}
	var rec Recording
	var closer io.Closer
	err := l.withLibraryLock(func() error {
		entry, err := l.recordingEntry(id)
		if err != nil {
			return err
		}
		handle, err := openLockedRecording(entry.abs, entry.rec.expectedIdentity())
		if err != nil {
			return err
		}
		rec = recordingFromEntry(entry)
		closer = handle
		return nil
	})
	if err != nil {
		return Recording{}, nil, err
	}
	return rec, closer, nil
}
