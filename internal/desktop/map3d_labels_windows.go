//go:build windows

package desktop

const (
	map3dModeVideoLabel = "Video"
	map3dModeMapLabel   = "3D Map"
	map3dModeSplitLabel = "Split"

	map3dPackDirLabel         = "3D Map Pack Directory"
	map3dPackDirPlaceholder   = "Path to map3d pack folder"
	map3dBrowseButtonLabel    = "Browse..."
	map3dBrowseDialogTitle    = "Select 3D Map Pack Directory"
	map3dSaveButtonLabel      = "Save"
	map3dPackReadyPrefix      = "Ready: "
	map3dPackMissingPrefix    = "Missing packing.json: "
	map3dPackSavedPrefix      = "Saved: "
	map3dPackSaveFailedPrefix = "Could not save config: "

	map3dLoadJSONButtonLabel = "Load Telemetry JSON..."
	map3dRetryButtonLabel    = "Retry"
	map3dLoadJSONDialogTitle = "Select PUBG Telemetry JSON"
	map3dJSONFilterName      = "Telemetry JSON (*.json)"

	map3dChooseRecordingText   = "Select a match to inspect 3D replay."
	map3dNoTelemetryText       = "No telemetry loaded for this match."
	map3dLoadingTelemetryText  = "Loading telemetry replay..."
	map3dTelemetryErrorPrefix  = "Telemetry error: "
	map3dAtlasMissingText      = "Map pack unavailable: set 3D Map Pack Directory in Settings."
	map3dUnsupportedMapText    = "3D map is not available for this match map."
	map3dViewportErrorText     = "3D viewport unavailable on this system."
	map3dLoadingWorldText      = "Loading 3D map tiles..."
	map3dMatchClockBadge       = "Match clock (not aligned)"
	map3dMatchClockAlignedText = "Match clock"

	map3dZonesLabel       = "Zones"
	map3dFullTrailLabel   = "Full Trail"
	map3dFollowLabel      = "Follow"
	map3dFloorLabel       = "Floor"
	map3dHideRoofsLabel   = "Hide Roofs"
	map3dCreasesLabel     = "Creases"
	map3dSSAOlabel        = "SSAO"
	map3dBasemapLabel     = "Satellite"
	map3dLOSLabel         = "LOS"
	map3dResetCameraLabel = "Reset Camera"
	map3dPlayLabel        = "Play"
	map3dPauseLabel       = "Pause"

	map3dLOSLoadingText   = "LOS: Loading tiles"
	map3dLOSNoTargetText  = "LOS: No target"
	map3dLOSNoSampleText  = "LOS: Waiting"
	map3dLOSBlockedPrefix = "LOS: Blocked "
	map3dLOSClearPrefix   = "LOS: Clear "
)

var map3dRoleNames = [12]string{
	"ground",
	"wall",
	"slab",
	"roof",
	"stair",
	"balcony",
	"yard",
	"rock",
	"deck",
	"dsm",
	"inferred",
	"official_map",
}

func map3dRoleName(role uint16) string {
	if int(role) < len(map3dRoleNames) {
		return map3dRoleNames[role]
	}
	return "solid"
}
