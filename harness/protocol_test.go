package harness

import (
	"encoding/json"
	"testing"
)

func TestAliasResolutionPreservesAmountsAndRejectsUnknowns(t *testing.T) {
	original := json.RawMessage(`{"amount":9007199254740993,"owner":"$maker","nested":["$maker","plain"]}`)
	resolved, err := ResolveJSON(original, map[string]string{"$maker": "thor1maker"})
	if err != nil {
		t.Fatal(err)
	}
	want := `{"amount":9007199254740993,"nested":["thor1maker","plain"],"owner":"thor1maker"}`
	if string(resolved) != want {
		t.Fatalf("resolved %s, want %s", resolved, want)
	}
	if _, err := ResolveJSON(original, map[string]string{"$other": "thor1other"}); err == nil {
		t.Fatal("unknown sender alias accepted")
	}
	if _, err := ResolveAddress("$unknown", nil); err == nil {
		t.Fatal("unknown address alias accepted")
	}
	plain := json.RawMessage(` {"owner":"plain"} `)
	unchanged, err := ResolveJSON(plain, map[string]string{"$maker": "thor1maker"})
	if err != nil || string(unchanged) != string(plain) {
		t.Fatalf("unchanged input was rewritten: %s, %v", unchanged, err)
	}
}
