//go:build !windows || !amd64

package map3d

func OpenTile([]byte) (*Tile, error)      { return nil, ErrUnsupported }
func (*Tile) Cast([]Job) error            { return ErrUnsupported }
func (*Tile) Name(uint32) (string, error) { return "", ErrUnsupported }
func (*Tile) Close() error                { return ErrUnsupported }

func OpenWorld(*Atlas, uintptr) (*World, error)    { return nil, ErrUnsupported }
func (*World) LoadTile(int32, int32) error         { return ErrUnsupported }
func (*World) Evict(int32, int32) error            { return ErrUnsupported }
func (*World) Neighborhood(*Focus) (Window, error) { return Window{}, ErrUnsupported }
func (*World) Stats() (Stats, error)               { return Stats{}, ErrUnsupported }
func (*World) QueryRayWorld([]WorldJob) error      { return ErrUnsupported }
func (*World) Clear() error                        { return ErrUnsupported }
func (*World) Close() error                        { return ErrUnsupported }

func CreateView(ViewDesc) (*View, error)  { return nil, ErrUnsupported }
func (*View) BindWorld(*World) error      { return ErrUnsupported }
func (*View) Resize(uint32, uint32) error { return ErrUnsupported }
func (*View) SetOverlay(Overlay) error    { return ErrUnsupported }
func (*View) SetCamera(Camera) error      { return ErrUnsupported }
func (*View) Append([]TrackPoint) error   { return ErrUnsupported }
func (*View) SeekMatchUs(int64) error     { return ErrUnsupported }
func (*View) PresentIfDirty() (FrameStatus, Status, error) {
	return FrameStatus{}, ErrUnsupported, ErrUnsupported
}
func (*View) SharedInfo() (Shared, error) { return Shared{}, ErrUnsupported }
func (*View) ClearTracks() error          { return ErrUnsupported }
func (*View) Close() error                { return ErrUnsupported }
