package map3d

import (
	"encoding/json/jsontext"
	"errors"
	"math"
	"strconv"
)

type packingRow struct {
	slug      string
	name      string
	origin    [3]float32
	bounds    [6]float32
	hasOrigin bool
	hasBounds bool
}

func readPackingRow(dec *jsontext.Decoder) (packingRow, error) {
	if tok, err := dec.ReadToken(); err != nil || tok.Kind() != '{' {
		return packingRow{}, errors.New("expected tile object")
	}
	var row packingRow
	for dec.PeekKind() != '}' {
		key, err := dec.ReadToken()
		if err != nil {
			return packingRow{}, err
		}
		if err := readPackingField(dec, key.String(), &row); err != nil {
			return packingRow{}, err
		}
	}
	_, err := dec.ReadToken()
	return row, err
}

func readPackingField(dec *jsontext.Decoder, key string, row *packingRow) error {
	switch key {
	case "slug":
		return readJSONString(dec, &row.slug)
	case "name":
		return readJSONString(dec, &row.name)
	case "origin":
		row.hasOrigin = true
		return readFloat32Array(dec, row.origin[:])
	case "bounds":
		row.hasBounds = true
		return readFloat32Array(dec, row.bounds[:])
	default:
		return dec.SkipValue()
	}
}

func readJSONString(dec *jsontext.Decoder, dst *string) error {
	tok, err := dec.ReadToken()
	if err != nil || tok.Kind() != '"' {
		return errors.New("expected string")
	}
	*dst = tok.String()
	return nil
}

func readFloat32Array(dec *jsontext.Decoder, dst []float32) error {
	if tok, err := dec.ReadToken(); err != nil || tok.Kind() != '[' {
		return errors.New("expected coordinate array")
	}
	for i := range dst {
		val, err := readFloat32Token(dec)
		if err != nil {
			return err
		}
		dst[i] = val
	}
	if tok, err := dec.ReadToken(); err != nil || tok.Kind() != ']' {
		return errors.New("unexpected coordinate array length")
	}
	return nil
}

func readFloat32Token(dec *jsontext.Decoder) (float32, error) {
	tok, err := dec.ReadToken()
	if err != nil || tok.Kind() != '0' {
		return 0, errors.New("invalid coordinate value")
	}
	val, err := strconv.ParseFloat(tok.String(), 32)
	if err != nil || math.IsNaN(val) || math.IsInf(val, 0) {
		return 0, errors.New("coordinate out of float32 range")
	}
	return float32(val), nil
}

func (r packingRow) metadata() (TileInfo, error) {
	if !r.hasOrigin || !r.hasBounds {
		return TileInfo{}, errors.New("missing tile coordinates")
	}
	for i := range 3 {
		if r.bounds[i] > r.bounds[i+3] {
			return TileInfo{}, errors.New("inverted tile bounds")
		}
	}
	return TileInfo{Name: r.name, Origin: r.origin, Bounds: r.bounds}, nil
}
