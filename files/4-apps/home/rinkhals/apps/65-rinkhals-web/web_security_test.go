package main

import (
	"net/http"
	"net/http/httptest"
	"testing"
)

func originRequest(method, host, origin string) *http.Request {
	r := httptest.NewRequest(method, "http://"+host+"/api/apps/x", nil)
	r.Host = host
	if origin != "" {
		r.Header.Set("Origin", origin)
	}
	return r
}

func TestSameOrigin(t *testing.T) {
	cases := []struct {
		host, origin string
		want         bool
	}{
		{"192.168.1.102:8090", "", true},                           // scripts, curl, the touch screen
		{"192.168.1.102:8090", "http://192.168.1.102:8090", true},  // the portal's own pages
		{"100.74.162.3:8090", "http://100.74.162.3:8090", true},    // over Tailscale
		{"192.168.1.102:8090", "http://localhost:5173", true},      // the Vite dev server
		{"192.168.1.102:8090", "https://evil.example", false},      // another site
		{"192.168.1.102:8090", "http://192.168.1.102:4409", false}, // another port is another site
		{"192.168.1.102:8090", "null", false},                      // sandboxed pages, local files
	}
	for _, c := range cases {
		if got := sameOrigin(originRequest("POST", c.host, c.origin)); got != c.want {
			t.Errorf("host %s origin %q: %v, want %v", c.host, c.origin, got, c.want)
		}
	}
	forwarded := originRequest("POST", "127.0.0.1:8090", "https://printer.example.ts.net")
	forwarded.Header.Set("X-Forwarded-Host", "printer.example.ts.net")
	if !sameOrigin(forwarded) {
		t.Error("a proxy's forwarded host is the portal's own")
	}
}

func TestCrossSiteChangesAreRefusedReadingIsNot(t *testing.T) {
	reached := 0
	handler := sameOriginMiddleware(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { reached++ }))
	for _, method := range []string{"POST", "PUT", "DELETE", "PATCH"} {
		rec := httptest.NewRecorder()
		handler.ServeHTTP(rec, originRequest(method, "192.168.1.102:8090", "https://evil.example"))
		if rec.Code != http.StatusForbidden {
			t.Errorf("cross-site %s: %d, want 403", method, rec.Code)
		}
	}
	for _, r := range []*http.Request{
		originRequest("GET", "192.168.1.102:8090", "https://evil.example"),
		originRequest("POST", "192.168.1.102:8090", "http://192.168.1.102:8090"),
		originRequest("POST", "192.168.1.102:8090", ""),
	} {
		handler.ServeHTTP(httptest.NewRecorder(), r)
	}
	if reached != 3 {
		t.Fatalf("reached %d times, want 3", reached)
	}
}

func TestTheTerminalWebSocketOnlyOpensForThePortal(t *testing.T) {
	if upgrader.CheckOrigin(originRequest("GET", "192.168.1.102:8090", "https://evil.example")) {
		t.Fatal("another site's page could open the root terminal")
	}
	if !upgrader.CheckOrigin(originRequest("GET", "192.168.1.102:8090", "http://192.168.1.102:8090")) {
		t.Fatal("the portal's own page could not open the terminal")
	}
}

func TestToolsArePostOnly(t *testing.T) {
	rec := httptest.NewRecorder()
	handleTools(rec, httptest.NewRequest("GET", "/api/tools?action=uninstall-rinkhals", nil))
	if rec.Code != http.StatusMethodNotAllowed {
		t.Fatalf("GET of a tool: %d, want 405", rec.Code)
	}
}

func TestUninstallIsRefusedDuringAPrint(t *testing.T) {
	saved := autoUpdateQueryPrinter
	t.Cleanup(func() { autoUpdateQueryPrinter = saved })
	autoUpdateQueryPrinter = func() ([]byte, error) {
		return idleQuery(`{"state":"printing"}`, `{"temperature":210,"target":210}`, coolBed, `{"is_active":true}`), nil
	}
	rec := httptest.NewRecorder()
	handleTools(rec, httptest.NewRequest("POST", "/api/tools?action=uninstall-rinkhals", nil))
	if rec.Code != http.StatusConflict {
		t.Fatalf("uninstall during a print: %d, want 409", rec.Code)
	}
}
