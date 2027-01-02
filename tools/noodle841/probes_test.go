// Original TeamWright comparison probes. Copy only into the disposable pinned
// Noodle loop package. Its test helpers provide scripted transport, not inference.
package loop

import (
	"context"
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"testing"
	"time"

	"github.com/poteto/noodle/config"
	loopruntime "github.com/poteto/noodle/runtime"
	"github.com/poteto/noodle/worktree"
)

const start841 = "def value(x): return 0\n"
const left841 = "def value(x): return x+1\n"
const right841 = "def value(x): return x*2\n"

func g841(t *testing.T, dir string, args ...string) string {
	t.Helper()
	c := exec.Command("git", args...)
	c.Dir = dir
	out, err := c.CombinedOutput()
	if err != nil {
		t.Fatalf("git %v: %v: %s", args, err, out)
	}
	return string(out)
}
func w841(t *testing.T, root, file, code string) {
	t.Helper()
	if err := os.WriteFile(filepath.Join(root, file), []byte(code), 0644); err != nil {
		t.Fatal(err)
	}
}
func r841(t *testing.T, root, file string) string {
	t.Helper()
	b, err := os.ReadFile(filepath.Join(root, file))
	if err != nil {
		t.Fatal(err)
	}
	return string(b)
}
func project841(t *testing.T) string {
	t.Helper()
	p := t.TempDir()
	g841(t, p, "init", "-qb", "main")
	g841(t, p, "config", "user.name", "Fixture")
	g841(t, p, "config", "user.email", "fixture@example.invalid")
	w841(t, p, ".gitignore", ".noodle/\n.worktrees\n")
	w841(t, p, "a.py", start841)
	w841(t, p, "b.py", start841)
	g841(t, p, "add", ".")
	g841(t, p, "commit", "-qm", "base")
	return p
}
func setup841(t *testing.T, root string, cap int, create bool) (*Loop, *mockRuntime) {
	t.Helper()
	rt := newMockRuntime()
	runtimeDir := filepath.Join(root, ".noodle")
	if err := os.MkdirAll(runtimeDir, 0755); err != nil {
		t.Fatal(err)
	}
	ordersPath := filepath.Join(runtimeDir, "orders.json")
	if create {
		orders := OrdersFile{Orders: []Order{
			testOrder("a", "execute", "execute", "claude", "offline-fixture"),
			testOrder("b", "execute", "execute", "claude", "offline-fixture"),
		}}
		if err := writeOrdersAtomic(ordersPath, orders); err != nil {
			t.Fatal(err)
		}
	}
	cfg := config.DefaultConfig()
	cfg.Mode = "supervised"
	cfg.Concurrency.MaxConcurrency = cap
	l := New(root, "noodle", cfg, Dependencies{
		Runtimes: map[string]loopruntime.Runtime{"process": rt},
		Worktree: &worktree.App{Root: root, IntegrationBranch: "main", Quiet: true},
		Adapter:  &fakeAdapterRunner{}, Mise: &fakeMise{}, Monitor: fakeMonitor{},
		Registry: testLoopRegistry(), Now: time.Now, OrdersFile: ordersPath,
	})
	return l, rt
}
func cycle841(t *testing.T, l *Loop) {
	t.Helper()
	if err := l.Cycle(context.Background()); err != nil {
		t.Fatal(err)
	}
}
func TestTeamWright841CapacityCancel(t *testing.T) {
	root := project841(t)
	l, rt := setup841(t, root, 1, true)
	cycle841(t, l)
	cycle841(t, l)
	if len(rt.calls) != 1 || len(l.cooks.activeCooksByOrder) != 1 {
		t.Fatalf("capacity: %d %d", len(rt.calls), len(l.cooks.activeCooksByOrder))
	}
	for _, c := range l.cooks.activeCooksByOrder {
		if err := l.controlStop(c.session.ID()); err != nil {
			t.Fatal(err)
		}
	}
	if rt.sessions[0].Status() != "killed" || len(l.cooks.activeCooksByOrder) != 0 {
		t.Fatal("not stopped")
	}
	if r841(t, root, "a.py") != start841 || r841(t, root, "b.py") != start841 {
		t.Fatal("cancel changed integration files")
	}
	// Deliberately call no more cycles: stopping a cook is not a mission cancellation.
	t.Log("capacity=1; one dispatch; active cook stopped; integration unchanged")
}
func TestTeamWright841RecoverReviewAndMerge(t *testing.T) {
	root := project841(t)
	l, rt := setup841(t, root, 2, true)
	cycle841(t, l)
	if len(rt.calls) != 2 || len(l.cooks.activeCooksByOrder) != 2 {
		t.Fatalf("dispatches=%d active=%d", len(rt.calls), len(l.cooks.activeCooksByOrder))
	}
	for id, c := range l.cooks.activeCooksByOrder {
		code := left841
		if id == "b" {
			code = right841
		}
		w841(t, c.worktreePath, id+".py", code)
		g841(t, c.worktreePath, "add", id+".py")
		g841(t, c.worktreePath, "commit", "-qm", "scripted proposal")
	}
	if r841(t, root, "a.py") != start841 || r841(t, root, "b.py") != start841 {
		t.Fatal("worktree changes leaked before merge")
	}
	for _, s := range rt.sessions {
		s.complete("completed")
	}
	cycle841(t, l)
	if len(l.cooks.pendingReview) != 2 || len(l.cooks.activeCooksByOrder) != 0 {
		t.Fatalf("review=%d active=%d", len(l.cooks.pendingReview), len(l.cooks.activeCooksByOrder))
	}
	// No running sessions; cease using the old loop and reopen persistent state.
	reopened, fresh := setup841(t, root, 2, false)
	if err := reopened.reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if len(reopened.cooks.pendingReview) != 2 {
		t.Fatalf("lost review: %d", len(reopened.cooks.pendingReview))
	}
	cycle841(t, reopened)
	// Reconcile injects an internal scheduling order. It is not user work.
	for _, call := range fresh.calls {
		if call.Name != "schedule" {
			t.Fatalf("user review dispatched again: %s", call.Name)
		}
	}
	if len(reopened.cooks.pendingReview) != 2 {
		t.Fatal("pending reviews lost after cycle")
	}
	for _, id := range []string{"a", "b"} {
		if err := reopened.controlMerge(id); err != nil {
			t.Fatal(err)
		}
	}
	if r841(t, root, "a.py") != left841 || r841(t, root, "b.py") != right841 {
		t.Fatal("merged bytes differ")
	}
	cmd := exec.Command("python3", "-IB", "-c", "import runpy; a=runpy.run_path('a.py')['value']; b=runpy.run_path('b.py')['value']; assert (a(3), b(3), a(7), b(7), a(5), b(5)) == (4,6,8,14,6,10)")
	cmd.Dir = root
	if out, err := cmd.CombinedOutput(); err != nil {
		t.Fatalf("recipient checks: %v %s", err, out)
	}
	before := g841(t, root, "rev-parse", "HEAD")
	if err := reopened.controlMerge("a"); err == nil {
		t.Fatal("duplicate review accepted")
	}
	if g841(t, root, "rev-parse", "HEAD") != before {
		t.Fatal("duplicate changed head")
	}
	t.Log("capacity=2; two isolated file proposals; two reviews recovered; no redispatch; merged both; duplicate approval refused")
}
func TestTeamWright841Conflict(t *testing.T) {
	root := project841(t)
	wt := &worktree.App{Root: root, IntegrationBranch: "main", Quiet: true}
	for _, id := range []string{"a", "b"} {
		if err := wt.Create(id); err != nil {
			t.Fatal(err)
		}
	}
	for id, code := range map[string]string{"a": left841, "b": right841} {
		p := worktree.WorktreePath(root, id)
		w841(t, p, "a.py", code)
		g841(t, p, "add", "a.py")
		g841(t, p, "commit", "-qm", "overlap")
	}
	if err := wt.Merge("a"); err != nil {
		t.Fatal(err)
	}
	before := g841(t, root, "rev-parse", "HEAD")
	var conflict *worktree.MergeConflictError
	if err := wt.Merge("b"); !errors.As(err, &conflict) {
		t.Fatalf("not typed conflict: %v", err)
	}
	if g841(t, root, "rev-parse", "HEAD") != before || r841(t, root, "a.py") != left841 {
		t.Fatal("conflict overwrote base")
	}
	if _, err := os.Stat(worktree.WorktreePath(root, "b")); err != nil {
		t.Fatal("conflict evidence lost")
	}
	t.Log("overlap: first merged; second typed conflict; integration head and first proposal preserved")
}

func TestTeamWright841ReviewCapacity(t *testing.T) {
	root := project841(t)
	l, rt := setup841(t, root, 1, true)
	cycle841(t, l)
	if len(rt.calls) != 1 {
		t.Fatal("expected one starting dispatch")
	}
	a := l.cooks.activeCooksByOrder["a"]
	if a == nil {
		t.Fatal("expected first a")
	}
	w841(t, a.worktreePath, "a.py", left841)
	g841(t, a.worktreePath, "add", "a.py")
	g841(t, a.worktreePath, "commit", "-qm", "scripted")
	rt.sessions[0].complete("completed")
	cycle841(t, l)
	if len(l.cooks.pendingReview) != 1 || l.cooks.pendingReview["a"] == nil {
		t.Fatal("review ownership lost")
	}
	if len(l.cooks.activeCooksByOrder) > 1 || l.cooks.activeCooksByOrder["a"] != nil {
		t.Fatal("active capacity or review reissue")
	}
	if r841(t, root, "a.py") != start841 {
		t.Fatal("merged without approval")
	}
	t.Logf("cap=1: calls=%d, active=%d, review=%d; integration unchanged", len(rt.calls), len(l.cooks.activeCooksByOrder), len(l.cooks.pendingReview))
}

func TestTeamWright841OrderedStage(t *testing.T) {
	root := project841(t)
	// Establish a single two-stage order before the scheduler starts.
	runtimeDir := filepath.Join(root, ".noodle")
	if err := os.MkdirAll(runtimeDir, 0755); err != nil {
		t.Fatal(err)
	}
	order := testOrder("a", "execute", "execute", "claude", "offline-fixture")
	order.Stages = append(order.Stages, testOrder("a", "reflect", "reflect", "claude", "offline-fixture").Stages[0])
	if err := writeOrdersAtomic(filepath.Join(runtimeDir, "orders.json"), OrdersFile{Orders: []Order{order}}); err != nil {
		t.Fatal(err)
	}
	l, rt := setup841(t, root, 2, false)
	cycle841(t, l)
	if len(rt.calls) != 1 {
		t.Fatal("dependent stage dispatched prematurely")
	}
	a := l.cooks.activeCooksByOrder["a"]
	if a == nil || a.stageIndex != 0 {
		t.Fatal("expected first stage")
	}
	w841(t, a.worktreePath, "a.py", left841)
	g841(t, a.worktreePath, "add", "a.py")
	g841(t, a.worktreePath, "commit", "-qm", "scripted")
	rt.sessions[0].complete("completed")
	cycle841(t, l)
	if len(rt.calls) != 1 || l.cooks.pendingReview["a"] == nil {
		t.Fatal("dependent stage before approval")
	}
	if err := l.controlMerge("a"); err != nil {
		t.Fatal(err)
	}
	cycle841(t, l)
	next := l.cooks.activeCooksByOrder["a"]
	if len(rt.calls) != 2 || next == nil || next.stageIndex != 1 {
		t.Fatal("dependent stage not dispatched after approval")
	}
	if r841(t, root, "a.py") != left841 {
		t.Fatal("first stage not merged")
	}
	t.Log("dependent stage waited for prior merge approval")
}
