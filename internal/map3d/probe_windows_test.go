//go:build windows && amd64

package map3d

import (
	"bytes"
	"compress/zlib"
	"encoding/binary"
	"hash/crc32"
	"math"
	"os"
	"path/filepath"
	"testing"
)

// Synthetic KTL1 tile with a 2.92 m storey, one triangle per slab.
// The first page is centred on the test atlas origin (73, 0, 73).
func stackedSlabs(t *testing.T) string {
	t.Helper()
	var raw, compressed, packet bytes.Buffer
	write := func(buf *bytes.Buffer, v any) {
		t.Helper()
		if err := binary.Write(buf, binary.LittleEndian, v); err != nil {
			t.Fatal(err)
		}
	}
	write(&raw, [3]float32{73, 0, 73})
	write(&raw, [5]uint32{1, 6, 2, 2, 2}) // pages, vertices, triangles, batches, spans
	write(&raw, [4]float32{})
	for _, y := range []uint16{0, 2920} {
		write(&raw, [3][4]uint16{{0, y, 0, 0}, {0, y, 4000, 0}, {4000, y, 0, 0}})
	}
	write(&raw, [6]uint16{})                 // normals do not affect intersections
	write(&raw, [6]uint32{0, 1, 1, 1, 1, 1}) // delta indices
	for _, floor := range []int16{0, 1} {
		write(&raw, [2]int16{floor, 2})
		write(&raw, [3]uint32{1, 3, 1})
		write(&raw, uint16(len("slab")))
		raw.WriteString("slab")
	}
	zw := zlib.NewWriter(&compressed)
	if _, err := zw.Write(raw.Bytes()); err != nil {
		t.Fatal(err)
	}
	if err := zw.Close(); err != nil {
		t.Fatal(err)
	}
	packet.WriteString("KTL1")
	write(&packet, [2]uint16{1, 1})
	write(&packet, [4]uint32{uint32(raw.Len()), uint32(compressed.Len()), crc32.ChecksumIEEE(raw.Bytes()), 0})
	packet.Write(compressed.Bytes())
	return packet.String()
}

func TestNativeFloorProbeContract(t *testing.T) {
	desktop := os.Getenv("KYBG_DESKTOP_BIN")
	if desktop == "" {
		t.Skip("run with the built desktop and DLL")
	}
	t.Setenv("PATH", filepath.Dir(desktop)+";"+os.Getenv("PATH"))
	root := bake(t, manifest)
	writeFixture(t, filepath.Join(root, "packed", "haven", "0_0.ktile"), stackedSlabs(t))
	atlas, err := DiscoverAtlas(root, "haven", "packed")
	if err != nil {
		t.Fatal(err)
	}
	w, err := OpenWorld(atlas, 1<<20)
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = w.Close() }()
	if err := w.LoadTile(0, 0); err != nil {
		t.Fatal(err)
	}
	jobs := FloorProbes([3]float32{74, 0.88, 74})
	if err := w.QueryRayWorld(jobs); err != nil {
		t.Fatal(err)
	}
	for floor, want := range []float64{0.88, 2.04} {
		ray := jobs[floor].Ray
		if ray.State != 1 || ray.HitFloor != int16(floor) || math.Abs(float64(ray.Metres)-want) > 1e-5 {
			t.Fatalf("expected slab %d at %.2f m, got %+v", floor, want, ray)
		}
	}
}
