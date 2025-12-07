{% raw %}
{{- define "ml-api.name" -}}
{{- .Chart.Name | trimSuffix "-chart" -}}
{{- end -}}

{{- define "ml-api.fullname" -}}
{{- printf "%s-%s" .Release.Name (include "ml-api.name" .) -}}
{{- end -}}
{% endraw %}
