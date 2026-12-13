from rest_framework import serializers

from .models import StudentWeakness, StudyAnalysis, StudyAnalysisStep


class StepSerializer(serializers.ModelSerializer):
    class Meta:
        model = StudyAnalysisStep
        fields = ["seq", "name", "status", "detail", "started_at", "finished_at"]


class AnalysisSummarySerializer(serializers.ModelSerializer):
    subject_name = serializers.CharField(source="subject.name", read_only=True)

    class Meta:
        model = StudyAnalysis
        fields = ["id", "subject", "subject_name", "status", "step", "error", "created_at", "finished_at"]


class AnalysisDetailSerializer(AnalysisSummarySerializer):
    steps = StepSerializer(many=True, read_only=True)

    class Meta(AnalysisSummarySerializer.Meta):
        fields = AnalysisSummarySerializer.Meta.fields + ["steps", "result_json"]


class WeaknessSerializer(serializers.ModelSerializer):
    subject_name = serializers.CharField(source="subject.name", read_only=True)

    class Meta:
        model = StudentWeakness
        fields = ["subject", "subject_name", "topic", "times_seen", "last_seen_at"]
