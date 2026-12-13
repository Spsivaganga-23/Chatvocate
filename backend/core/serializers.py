from rest_framework import serializers


class ChatRequestSerializer(serializers.Serializer):
    session_id = serializers.CharField(max_length=80)
    message = serializers.CharField(max_length=4000, trim_whitespace=True)


class SectionQuerySerializer(serializers.Serializer):
    q = serializers.CharField(required=False, allow_blank=True, max_length=100)
