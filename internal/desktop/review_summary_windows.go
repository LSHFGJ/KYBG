//go:build windows

package desktop

import (
	"strings"

	"github.com/LSHFGJ/KYBG/internal/matchreview"
	"github.com/LSHFGJ/KYBG/internal/pubgapi"
	"github.com/egoist/mygo"
)

type reviewSummarySource struct {
	matchID string
	player  string
}

func (a *app) loadReviewSummary(data matchreview.Review) {
	r := &a.review
	id := r.selected.ID
	source := reviewSummarySource{matchID: data.MatchID, player: strings.ToLower(data.Player)}
	if id == "" || source.matchID == "" || source.player == "" || r.summarySources[id] == source {
		return
	}
	if r.summarySources == nil {
		r.summarySources = make(map[string]reviewSummarySource)
		r.summaries = make(map[string]pubgapi.MatchSummary)
	}
	r.summarySources[id] = source
	delete(r.summaries, id)
	ctx := r.ctx
	go func() {
		summary, err := pubgapi.FetchMatchSummary(ctx, source.matchID, data.Player)
		mygo.RunOnMain(func() {
			if a.closed || ctx.Err() != nil || a.review.summarySources[id] != source {
				return
			}
			if err != nil {
				delete(a.review.summarySources, id)
				return
			}
			a.review.summaries[id] = summary
			a.window.Invalidate()
		})
	}()
}
