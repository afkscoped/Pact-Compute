{{- define "pact.name" -}}
{{- if contains "pact" .Release.Name }}{{ .Release.Name | trunc 50 | trimSuffix "-" }}{{ else }}{{ printf "%s-pact" .Release.Name | trunc 50 | trimSuffix "-" }}{{ end }}
{{- end }}

{{- define "pact.selector" -}}
app.kubernetes.io/name: pact
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}

{{- define "pact.labels" -}}
{{ include "pact.selector" . }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version }}
{{- end }}

{{- define "pact.image" -}}
{{ .Values.image.repository }}:{{ .Values.image.tag | default .Chart.AppVersion }}
{{- end }}

{{/* Cluster-wide objects carry the namespace too, so two installations never share one. */}}
{{- define "pact.clusterName" -}}
{{ .Release.Namespace }}-{{ include "pact.name" . }}
{{- end }}

{{- define "pact.requiredKeys" -}}
PACT_DATABASE_URL PACT_ADMIN_PASSWORD PACT_SIGNING_SECRET PACT_RUNNER_TOKEN
{{- end }}

{{/*
The Secret's name. Stops when none is set. When helm is connected to a cluster it also stops when the Secret or one of
its keys is missing; `helm template` and `helm lint` have no cluster (kube-system is not found) and skip that part.
Without a key the app would start with a random password or signing secret that nobody knows.
*/}}
{{- define "pact.secretName" -}}
{{- $name := required "existingSecret is not set. Create a Kubernetes Secret for PACT and pass its name: --set existingSecret=<name> (see deploy/HELM.md)." .Values.existingSecret -}}
{{- if lookup "v1" "Namespace" "" "kube-system" -}}
{{- $secret := lookup "v1" "Secret" .Release.Namespace $name -}}
{{- if not $secret -}}
{{- fail (printf "The Secret %q does not exist in namespace %q. Create it first (see deploy/HELM.md)." $name .Release.Namespace) -}}
{{- end -}}
{{- range $key := splitList " " (include "pact.requiredKeys" .) -}}
{{- if not (get ($secret.data | default dict) $key) -}}
{{- fail (printf "The Secret %q has no value for the key %s (see deploy/HELM.md)." $name $key) -}}
{{- end -}}
{{- end -}}
{{- end -}}
{{- $name -}}
{{- end }}

{{- define "pact.podSecurity" -}}
runAsNonRoot: true
runAsUser: 10001
runAsGroup: 10001
fsGroup: 10001
fsGroupChangePolicy: OnRootMismatch
seccompProfile: {type: RuntimeDefault}
{{- end }}

{{- define "pact.containerSecurity" -}}
allowPrivilegeEscalation: false
readOnlyRootFilesystem: true
capabilities: {drop: [ALL]}
{{- end }}

{{/* Enough to reach the database and nothing else: the migration Job and the wait step get no other secret. */}}
{{- define "pact.databaseEnv" -}}
- name: PACT_DATABASE_URL
  valueFrom: {secretKeyRef: {name: {{ include "pact.secretName" . | quote }}, key: PACT_DATABASE_URL}}
- {name: PACT_DB_TLS, value: {{ ternary "1" "0" .Values.database.tls | quote }}}
- {name: PACT_STATE_DIR, value: /tmp/state}
{{- end }}
