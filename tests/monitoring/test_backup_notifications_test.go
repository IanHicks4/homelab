package monitoring

import (
	"bytes"
	"path/filepath"
	"strings"
	"testing"
	"text/template"
)

type alert struct {
	Status      string
	Labels      map[string]string
	Annotations map[string]string
}

func TestCandidateNotificationMessages(t *testing.T) {
	path := filepath.Join("..", "..", "configs", "monitoring", "backup-status-notifications.candidate.tmpl")
	tmpl, err := template.ParseFiles(path)
	if err != nil {
		t.Fatal(err)
	}
	var title bytes.Buffer
	if err := tmpl.ExecuteTemplate(&title, "homelab.backup.title", nil); err != nil {
		t.Fatal(err)
	}
	if title.String() != "Backup alert notifications" {
		t.Fatalf("unexpected notification title: %q", title.String())
	}
	render := func(t *testing.T, alerts ...alert) string {
		t.Helper()
		var output bytes.Buffer
		if err := tmpl.ExecuteTemplate(&output, "homelab.backup.message", struct{ Alerts []alert }{alerts}); err != nil {
			t.Fatal(err)
		}
		return output.String()
	}
	requireText := func(t *testing.T, message string, expected ...string) {
		t.Helper()
		for _, value := range expected {
			if !strings.Contains(message, value) {
				t.Errorf("message is missing %q: %s", value, message)
			}
		}
	}

	t.Run("mixed group uses each instance status", func(t *testing.T) {
		firing := alert{Status: "firing", Labels: map[string]string{
			"condition": "recovery_age", "severity": "critical", "service": "vaultwarden",
		}}
		resolved := alert{Status: "resolved", Labels: map[string]string{
			"condition": "recovery_age", "severity": "critical", "service": "paperless",
		}, Annotations: map[string]string{"grafana_state_reason": "MissingSeries"}}
		message := render(t, firing, resolved)
		requireText(t, message,
			"[firing] critical workload · recovery_age · vaultwarden",
			"[resolved] critical workload · recovery_age · paperless\nGrafana reported MissingSeries for this instance.",
			"Firing workload alerts report a predicate that evaluated as firing.",
			"Resolved workload alerts are no longer firing. This alone cannot confirm backup or application recovery.")
	})

	t.Run("generated incidents ignore inherited workload copy and severity", func(t *testing.T) {
		build := func(name, status, rule string) alert {
			return alert{Status: status, Labels: map[string]string{
				"alertname": name, "datasource_uid": "lab-prometheus", "rulename": rule,
				"condition": "recovery_age", "severity": "warning", "service": "vaultwarden",
			}, Annotations: map[string]string{"summary": "Vaultwarden backup recovered", "grafana_state_reason": "MissingSeries"}}
		}
		message := render(t, build("DatasourceError", "firing", "First rule"),
			build("DatasourceError", "firing", "Second rule"), build("DatasourceNoData", "resolved", "Third rule"))
		requireText(t, message,
			"[firing] critical monitoring · DatasourceError · datasource lab-prometheus · originating rule First rule",
			"[firing] critical monitoring · DatasourceError · datasource lab-prometheus · originating rule Second rule",
			"[resolved] critical monitoring · DatasourceNoData · datasource lab-prometheus · originating rule Third rule",
			"Previously resolved workload alerts may still represent outstanding failures.",
			"Verify that monitoring coverage has returned and reassess affected workloads.",
			"Grafana reported MissingSeries for this instance.")
		if strings.Contains(message, "warning") || strings.Contains(message, "vaultwarden") || strings.Contains(message, "backup recovered") {
			t.Errorf("message inherited workload labels or wording: %s", message)
		}
		if strings.Count(message, "Grafana reported MissingSeries for this instance.") != 1 {
			t.Errorf("expected a state reason only for the resolved instance: %s", message)
		}
		if strings.Count(message, "Firing monitoring alerts report") != 1 {
			t.Errorf("expected one shared firing explanation in the grouped message: %s", message)
		}
	})

	t.Run("candidate monitoring conditions keep severity", func(t *testing.T) {
		for _, tc := range []struct{ condition, severity string }{
			{"target_unavailable", "critical"}, {"collector_missing", "critical"},
			{"workload_telemetry_lost", "critical"}, {"workload_telemetry_lost", "warning"},
			{"collector_stale_or_invalid", "warning"}, {"textfile_scrape_error", "warning"},
			{"ssd_series_missing", "warning"}, {"restic_maintenance_telemetry_lost", "warning"},
		} {
			message := render(t, alert{Status: "firing", Labels: map[string]string{
				"condition": tc.condition, "severity": tc.severity,
			}})
			requireText(t, message, "[firing] "+tc.severity+" monitoring · "+tc.condition)
		}
	})
}
