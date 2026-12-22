package map3d

import (
	"encoding/json/jsontext"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"unicode/utf8"
)

const (
	maxManifestBytes = 16 << 20
	maxTileBytes     = 129 << 20
	maxTileRows      = 65536
	manifestName     = "packing.json"
)

var variants = []string{"exact_zstd", "exact", "zstd", "packed"}

// TileInfo uses the native packing order [minX,minY,minZ,maxX,maxY,maxZ].
// Name is relative to the variant directory.
type TileInfo struct {
	Name   string
	Origin [3]float32
	Bounds [6]float32
}

type Atlas struct {
	Root    string
	Map     Map
	Variant string
	Tiles   map[Cell]TileInfo
	Bounds  [6]float32
}

func validRoot(root string) bool {
	if root == "" || !utf8.ValidString(root) || strings.ContainsRune(root, 0) {
		return false
	}
	for _, segment := range strings.Split(strings.ReplaceAll(root, `\`, "/"), "/") {
		if segment == ".." {
			return false
		}
	}
	return true
}

func validateDiscoverArgs(root, mapName, variant string) (Map, error) {
	m, ok := LookupMap(mapName)
	if !ok || !validRoot(root) || (variant != "" && !slices.Contains(variants, variant)) {
		return Map{}, errors.New("invalid atlas root, map or variant")
	}
	return m, nil
}

// DiscoverAtlas checks the local packing.json and every indexed file of the
// selected map. Empty variant prefers exact_zstd, exact, zstd, then packed.
// Native decoding checks the tile payload and its origin when loaded.
func DiscoverAtlas(root, mapName, variant string) (*Atlas, error) {
	m, err := validateDiscoverArgs(root, mapName, variant)
	if err != nil {
		return nil, err
	}
	path, err := filepath.Abs(root)
	if err != nil {
		return nil, err
	}
	dir, err := os.OpenRoot(path)
	if err != nil {
		return nil, err
	}
	defer func() { _ = dir.Close() }()
	cacheKey := atlasCacheKey{root: path, slug: m.Slug, variant: variant}
	size, modTime, statOK := manifestStat(dir)
	if statOK {
		if cached := lookupAtlasCache(cacheKey, size, modTime); cached != nil {
			return cached, nil
		}
	}
	a := &Atlas{Root: path, Map: m, Tiles: make(map[Cell]TileInfo)}
	if err := a.readManifest(dir); err != nil {
		return nil, fmt.Errorf("read atlas index: %w", err)
	}
	found, err := a.selectVariant(dir, variant)
	if err == nil && statOK {
		storeAtlasCache(cacheKey, size, modTime, found)
	}
	return found, err
}

func (a *Atlas) selectVariant(dir *os.Root, variant string) (*Atlas, error) {
	var err error
	for _, name := range variants {
		if variant != "" && variant != name {
			continue
		}
		err = a.validateFiles(dir, name)
		if err == nil {
			a.Variant = name
			return a, nil
		}
	}
	return nil, fmt.Errorf("no complete tile variant for %s: %w", a.Map.Slug, err)
}

func checkFile(dir *os.Root, name string, limit int64) error {
	info, err := dir.Lstat(name)
	if err != nil {
		return err
	}
	if !info.Mode().IsRegular() || info.Size() <= 0 || info.Size() > limit {
		return fmt.Errorf("invalid atlas file %s", name)
	}
	return nil
}

func (a *Atlas) validateFiles(dir *os.Root, variant string) error {
	subdir := filepath.Join(variant, a.Map.Slug)
	for _, path := range []string{variant, subdir} {
		info, err := dir.Lstat(path)
		if err != nil {
			return err
		}
		if !info.IsDir() {
			return fmt.Errorf("invalid atlas directory %s", path)
		}
	}
	entries, err := readRegularDirEntries(dir, subdir)
	if err != nil {
		return err
	}
	return a.verifyTileEntries(subdir, entries)
}

func readRegularDirEntries(dir *os.Root, subdir string) (map[string]os.DirEntry, error) {
	f, err := dir.Open(subdir)
	if err != nil {
		return nil, err
	}
	defer func() { _ = f.Close() }()
	dirEntries, err := f.ReadDir(-1)
	if err != nil {
		return nil, err
	}
	entries := make(map[string]os.DirEntry, len(dirEntries))
	for _, entry := range dirEntries {
		if entry.Type().IsRegular() {
			entries[entry.Name()] = entry
		}
	}
	return entries, nil
}

func (a *Atlas) verifyTileEntries(subdir string, entries map[string]os.DirEntry) error {
	prefix := a.Map.Slug + "/"
	for _, tile := range a.Tiles {
		base := strings.TrimPrefix(tile.Name, prefix)
		entry, ok := entries[base]
		if !ok {
			return fmt.Errorf("missing or non-regular atlas file %s", filepath.Join(subdir, base))
		}
		info, err := entry.Info()
		if err != nil || !info.Mode().IsRegular() || info.Size() <= 0 || info.Size() > maxTileBytes {
			return fmt.Errorf("invalid atlas file %s", filepath.Join(subdir, base))
		}
	}
	return nil
}

func (a *Atlas) readManifest(dir *os.Root) error {
	if err := checkFile(dir, manifestName, maxManifestBytes); err != nil {
		return err
	}
	f, err := dir.Open(manifestName)
	if err != nil {
		return err
	}
	defer func() { _ = f.Close() }()
	input := &io.LimitedReader{R: f, N: maxManifestBytes + 1}
	dec := jsontext.NewDecoder(input)
	if err := a.readIndex(dec); err != nil {
		return err
	}
	if _, err := dec.ReadToken(); err != io.EOF || input.N == 0 {
		return errors.New("trailing data or oversized index")
	}
	if len(a.Tiles) == 0 {
		return errors.New("no indexed tiles for map")
	}
	return nil
}

func (a *Atlas) readIndex(dec *jsontext.Decoder) error {
	if token, err := dec.ReadToken(); err != nil || token.Kind() != '{' {
		return errors.New("expected packing object")
	}
	for dec.PeekKind() != '}' {
		key, err := dec.ReadToken()
		if err != nil {
			return err
		}
		if key.String() == "tiles" {
			err = a.readTiles(dec)
		} else {
			err = dec.SkipValue()
		}
		if err != nil {
			return err
		}
	}
	_, err := dec.ReadToken()
	return err
}

func (a *Atlas) readTiles(dec *jsontext.Decoder) error {
	if token, err := dec.ReadToken(); err != nil || token.Kind() != '[' {
		return errors.New("expected tile array")
	}
	for n := 0; dec.PeekKind() != ']'; n++ {
		if n >= maxTileRows {
			return errors.New("too many tile rows")
		}
		row, err := readPackingRow(dec)
		if err != nil {
			return err
		}
		if err := a.indexTile(row); err != nil {
			return fmt.Errorf("tile %d: %w", n, err)
		}
	}
	_, err := dec.ReadToken()
	return err
}

func parseCell(file string) (Cell, bool) {
	x, z, ok := strings.Cut(strings.TrimSuffix(file, ".ktile"), "_")
	if !ok {
		return Cell{}, false
	}
	i, errX := strconv.ParseUint(x, 10, 12)
	j, errZ := strconv.ParseUint(z, 10, 12)
	canonical := fmt.Sprintf("%d_%d.ktile", i, j)
	return Cell{int32(i), int32(j)}, errX == nil && errZ == nil && file == canonical
}

func (a *Atlas) indexTile(row packingRow) error {
	slug, file, _ := strings.Cut(row.name, "/")
	if row.slug != "" && row.slug != slug {
		return errors.New("mismatched tile slug")
	}
	if row.name == "m3-fixed/scene.ktile" {
		return nil
	}
	m, ok := LookupMap(slug)
	cell, valid := parseCell(file)
	if !ok || m.Slug != slug || !valid {
		return errors.New("invalid tile path")
	}
	if m != a.Map {
		return nil
	}
	return a.addTile(row, cell)
}

func (a *Atlas) addTile(row packingRow, cell Cell) error {
	m := a.Map
	if _, found := a.Tiles[cell]; found {
		return errors.New("duplicate tile")
	}
	tile, err := row.metadata()
	if err != nil {
		return err
	}
	x := m.West + TileMetres*float64(cell.X)
	z := m.North + TileMetres*float64(cell.Z)
	if x >= m.East || z >= m.South || tile.Origin != [3]float32{float32(x + TileMetres/2), 0, float32(z + TileMetres/2)} {
		return errors.New("tile origin does not match grid")
	}
	a.include(tile.Bounds)
	a.Tiles[cell] = tile
	return nil
}

func (a *Atlas) include(b [6]float32) {
	if len(a.Tiles) == 0 {
		a.Bounds = b
		return
	}
	for i := range 3 {
		a.Bounds[i] = min(a.Bounds[i], b[i])
		a.Bounds[i+3] = max(a.Bounds[i+3], b[i+3])
	}
}
