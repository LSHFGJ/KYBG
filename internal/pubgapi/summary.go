package pubgapi

import (
	"context"
	"encoding/json"
	"strings"
	"time"
)

// MatchSummary holds match-level metadata and a single player's summary
// statistics decoded from the official PUBG Steam Matches endpoint.
type MatchSummary struct {
	GameMode        string
	MatchType       string
	CreatedAt       time.Time
	Entrants        *int
	Placement       *int
	Kills           *int
	Knockdowns      *int
	Assists         *int
	Damage          *float64
	SurvivalSeconds *float64
}

type summaryMatchDocument struct {
	Data     summaryMatchResource   `json:"data"`
	Included []summaryIncludedEntry `json:"included"`
}

type summaryMatchResource struct {
	Type          string                    `json:"type"`
	ID            string                    `json:"id"`
	Attributes    summaryMatchAttributes    `json:"attributes"`
	Relationships summaryMatchRelationships `json:"relationships"`
}

type summaryMatchAttributes struct {
	ShardID   string `json:"shardId"`
	GameMode  string `json:"gameMode"`
	MatchType string `json:"matchType"`
	CreatedAt string `json:"createdAt"`
}

type summaryMatchRelationships struct {
	Rosters summaryRelationshipList `json:"rosters"`
}

type summaryRelationshipList struct {
	Data []resourceIdentifier `json:"data"`
}

type summaryIncludedEntry struct {
	Type       string          `json:"type"`
	ID         string          `json:"id"`
	Attributes json.RawMessage `json:"attributes"`
}

type summaryParticipantAttributes struct {
	ShardID string                   `json:"shardId"`
	Stats   *summaryParticipantStats `json:"stats"`
}

type summaryParticipantStats struct {
	Name         string   `json:"name"`
	WinPlace     *int     `json:"winPlace"`
	Kills        *int     `json:"kills"`
	DBNOs        *int     `json:"DBNOs"`
	Assists      *int     `json:"assists"`
	DamageDealt  *float64 `json:"damageDealt"`
	TimeSurvived *float64 `json:"timeSurvived"`
}

// FetchMatchSummary looks up a Steam match by UUID on the official PUBG API
// without an auth token and returns the summary for the matching player.
func FetchMatchSummary(ctx context.Context, matchID, player string) (MatchSummary, error) {
	return productionClient.fetchMatchSummary(ctx, matchID, player)
}

func (c *client) fetchMatchSummary(ctx context.Context, matchID, player string) (MatchSummary, error) {
	player = strings.TrimSpace(player)
	if ctx == nil || player == "" {
		return MatchSummary{}, ErrInvalidArgument
	}
	if err := ctx.Err(); err != nil {
		return MatchSummary{}, err
	}
	canonicalID, err := validateMatchID(matchID)
	if err != nil {
		return MatchSummary{}, err
	}
	if c.requestTimeout > 0 {
		var cancel context.CancelFunc
		ctx, cancel = context.WithTimeout(ctx, c.requestTimeout)
		defer cancel()
	}
	body, err := c.fetchMatchDocumentBytes(ctx, canonicalID)
	if err != nil {
		return MatchSummary{}, err
	}
	return parseMatchSummary(body, canonicalID, player)
}

func parseMatchSummary(body []byte, expectedMatchID, player string) (MatchSummary, error) {
	var doc summaryMatchDocument
	if err := json.Unmarshal(body, &doc); err != nil {
		return MatchSummary{}, ErrInvalidResponse
	}
	if err := validateMatchResource(matchResource{
		Type: doc.Data.Type,
		ID:   doc.Data.ID,
		Attributes: matchAttributes{
			ShardID: doc.Data.Attributes.ShardID,
		},
	}, expectedMatchID); err != nil {
		return MatchSummary{}, err
	}

	createdAt, err := parseSummaryCreatedAt(doc.Data.Attributes.CreatedAt)
	if err != nil {
		return MatchSummary{}, err
	}

	stats, err := findUniqueParticipantStats(doc.Included, player)
	if err != nil {
		return MatchSummary{}, err
	}

	return MatchSummary{
		GameMode:        strings.TrimSpace(doc.Data.Attributes.GameMode),
		MatchType:       strings.TrimSpace(doc.Data.Attributes.MatchType),
		CreatedAt:       createdAt,
		Entrants:        deriveSubstantiatedEntrants(doc.Data.Relationships.Rosters.Data, doc.Included),
		Placement:       stats.WinPlace,
		Kills:           stats.Kills,
		Knockdowns:      stats.DBNOs,
		Assists:         stats.Assists,
		Damage:          stats.DamageDealt,
		SurvivalSeconds: stats.TimeSurvived,
	}, nil
}

func parseSummaryCreatedAt(raw string) (time.Time, error) {
	trimmed := strings.TrimSpace(raw)
	if trimmed == "" {
		return time.Time{}, nil
	}
	parsed, err := time.Parse(time.RFC3339Nano, trimmed)
	if err != nil {
		return time.Time{}, ErrInvalidResponse
	}
	return parsed, nil
}

func findUniqueParticipantStats(included []summaryIncludedEntry, player string) (*summaryParticipantStats, error) {
	var matched *summaryParticipantStats
	for _, entry := range included {
		stats, ok, err := matchParticipantEntry(entry, player)
		if err != nil {
			return nil, err
		}
		if !ok {
			continue
		}
		if matched != nil {
			return nil, ErrInvalidResponse
		}
		matched = stats
	}
	if matched == nil {
		return nil, ErrInvalidResponse
	}
	return matched, nil
}

func matchParticipantEntry(entry summaryIncludedEntry, player string) (*summaryParticipantStats, bool, error) {
	if entry.Type != "participant" || len(entry.Attributes) == 0 || string(entry.Attributes) == "null" {
		return nil, false, nil
	}
	var attrs summaryParticipantAttributes
	if err := json.Unmarshal(entry.Attributes, &attrs); err != nil {
		return nil, false, ErrInvalidResponse
	}
	if attrs.Stats == nil || !strings.EqualFold(attrs.Stats.Name, player) {
		return nil, false, nil
	}
	if attrs.ShardID != "" && attrs.ShardID != officialShard {
		return nil, false, ErrInvalidResponse
	}
	return attrs.Stats, true, nil
}

func deriveSubstantiatedEntrants(refs []resourceIdentifier, included []summaryIncludedEntry) *int {
	referenced, ok := collectReferencedRosterIDs(refs)
	if !ok {
		return nil
	}
	matched := make(map[string]struct{}, len(referenced))
	for _, entry := range included {
		if entry.Type != "roster" || entry.ID == "" {
			continue
		}
		if _, linked := referenced[entry.ID]; linked {
			matched[entry.ID] = struct{}{}
		}
	}
	if len(matched) != len(referenced) {
		return nil
	}
	count := len(matched)
	return &count
}

func collectReferencedRosterIDs(refs []resourceIdentifier) (map[string]struct{}, bool) {
	if len(refs) == 0 {
		return nil, false
	}
	referenced := make(map[string]struct{}, len(refs))
	for _, ref := range refs {
		if ref.Type != "roster" || ref.ID == "" {
			return nil, false
		}
		referenced[ref.ID] = struct{}{}
	}
	return referenced, true
}
