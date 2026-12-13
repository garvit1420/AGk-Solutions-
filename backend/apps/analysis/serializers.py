from rest_framework import serializers

from .models import StudentWeakness, StudyAnalysisStep


class StepSerializer(serializers.ModelSerializer):
    class Meta:
        model = StudyAnalysisStep
        fields = ["seq", "name", "status", "detail", "started_at", "finished_at"]


class WeaknessSerializer(serializers.ModelSerializer):
    subject_name = serializers.CharField(source="subject.name", read_only=True)

    class Meta:
        model = StudentWeakness
        fields = ["subject", "subject_name", "topic", "times_seen", "last_seen_at"]
