package pubgtelemetry

import "time"

// TacticsReplay contains structured tactical state, timeline events, zone snapshots,
// and match hygiene audit results decoded from a PUBG telemetry stream.
type TacticsReplay struct {
	MatchID  string
	Map      string
	Start    time.Time
	Zones    []ZoneSnapshot
	Players  map[string]*TacticsPlayerState
	Timeline []TacticsEvent
	Hygiene  HygieneReport
}

// TacticsEvent represents a single normalized tactical timeline entry with actor
// inventory and pre-event health context.
type TacticsEvent struct {
	At             time.Time
	Elapsed        float64
	Kind           string
	ActorID        string
	ActorTeam      int
	TargetID       string
	TargetTeam     int
	Detail         string
	Location       *Location
	Damage         float64
	DistanceM      float64
	HealthBefore   float64
	ActorInventory *InventorySnapshot
}

// InventorySnapshot captures a player's gear levels, consumable counts,
// and inventory tracking confidence at an event timestamp.
type InventorySnapshot struct {
	HelmetLv   int
	VestLv     int
	BackpackLv int
	Throwables map[string]int
	Aids       map[string]int
	Confidence float64
}

// HealthSample stores a positive health observation at an elapsed match time.
type HealthSample struct {
	Elapsed float64
	Health  float64
}

// TacticsPlayerState tracks a participant's live vitals, gear, consumables,
// combat statistics, and recent health sliding window.
type TacticsPlayerState struct {
	AccountID    string
	Name         string
	TeamID       int
	Health       float64
	HealthHist   []HealthSample
	Alive        bool
	Groggy       bool
	InBlueZone   bool
	InVehicle    bool
	Location     Location
	HasLoc       bool
	LastLocT     float64
	HelmetLv     int
	VestLv       int
	BackpackLv   int
	Throwables   map[string]int
	Aids         map[string]int
	InvEvents    int
	InvAnomalies int
	Kills        int
	HeadshotHits int
	TotalGunHits int
	LongHSKills  int
	TotalDamage  float64
	FireCount    int
}

// FlaggedAccount describes a player flagged by the match hygiene outlier audit.
type FlaggedAccount struct {
	AccountHash string
	TeamID      int
	Reasons     []string
}

// HygieneReport summarizes squad distribution, bot ratio, and combat outlier flags.
type HygieneReport struct {
	TotalPlayers    int
	StartTeams      int
	FullSquadRatio  float64
	MalformedSquads bool
	Bots            int
	BotRatio        float64
	FlaggedAccounts []FlaggedAccount
	HasAnomaly      bool
}

// rawTacticsChar extends character fields needed by tactical state tracking.
type rawTacticsChar struct {
	AccountID    string       `json:"accountId"`
	Name         string       `json:"name"`
	TeamID       int          `json:"teamId"`
	Health       *float64     `json:"health"`
	IsInBlueZone *bool        `json:"isInBlueZone"`
	Location     *rawLocation `json:"location"`
}

// rawTacticsItem represents an item payload in pickup/drop/equip/use events.
type rawTacticsItem struct {
	ItemID     string `json:"itemId"`
	StackCount int    `json:"stackCount"`
}

// rawTacticsDamageInfo captures nested damage metadata in LogPlayerKillV2.
type rawTacticsDamageInfo struct {
	Distance     float64 `json:"distance"`
	DamageReason string  `json:"damageReason"`
}

// rawTacticsEvent is a superset envelope for decoding tactical telemetry events.
type rawTacticsEvent struct {
	At               string                    `json:"_D"`
	MatchID          string                    `json:"MatchId"`
	MapName          string                    `json:"mapName"`
	Characters       []rawTacticsCharWrap      `json:"characters"`
	Character        *rawTacticsChar           `json:"character"`
	Attacker         *rawTacticsChar           `json:"attacker"`
	Victim           *rawTacticsChar           `json:"victim"`
	Killer           *rawTacticsChar           `json:"killer"`
	Finisher         *rawTacticsChar           `json:"finisher"`
	Reviver          *rawTacticsChar           `json:"reviver"`
	Item             *rawTacticsItem           `json:"item"`
	Weapon           *rawTacticsItem           `json:"weapon"`
	Vehicle          *rawTacticsVehicle        `json:"vehicle"`
	GameState        *rawState                 `json:"gameState"`
	Common           struct{ IsGame *float64 } `json:"common"`
	Phase            *int                      `json:"phase"`
	ElapsedTime      float64                   `json:"elapsedTime"`
	HealAmount       float64                   `json:"healAmount"`
	Damage           float64                   `json:"damage"`
	DamageCauserName string                    `json:"damageCauserName"`
	DamageReason     string                    `json:"damageReason"`
	Distance         float64                   `json:"distance"`
	FinishDamageInfo *rawTacticsDamageInfo     `json:"finishDamageInfo"`
	FireCount        int                       `json:"fireCount"`
	Location         *rawLocation              `json:"location"`
}

type rawTacticsCharWrap struct {
	Character *rawTacticsChar `json:"character"`
	AccountID string          `json:"accountId"`
	Name      string          `json:"name"`
	TeamID    int             `json:"teamId"`
}

type rawTacticsVehicle struct {
	VehicleID   string `json:"vehicleId"`
	VehicleType string `json:"vehicleType"`
}
