import json
import os
import re
import uuid

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .assistant import LLM_KEY_REQUIRED, LLMServiceError, UNAVAILABLE, answer_question, retrieve
from .database import (
    add_message,
    clear_session,
    create_session,
    get_section,
    list_sections,
    read_messages,
)
from .serializers import ChatRequestSerializer, SectionQuerySerializer


SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")


class HealthView(APIView):
    def get(self, request):
        return Response({"name": "Chatvocate", "status": "ok", "source": "supplied IPC PDF"})


class SectionsView(APIView):
    def get(self, request):
        serializer = SectionQuerySerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        query = serializer.validated_data.get("q", "")
        return Response({"sections": list_sections(query=query, limit=200), "query": query})


class SectionDetailView(APIView):
    def get(self, request, number):
        section = get_section(number)
        if not section:
            return Response({"detail": "Section not found in the supplied IPC PDF."}, status=status.HTTP_404_NOT_FOUND)
        return Response(section)


class HistoryView(APIView):
    def get(self, request, session_id):
        if not SESSION_ID_RE.fullmatch(session_id):
            return Response({"detail": "Invalid session id."}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"session_id": session_id, "messages": read_messages(session_id)})

    def delete(self, request, session_id):
        if not SESSION_ID_RE.fullmatch(session_id):
            return Response({"detail": "Invalid session id."}, status=status.HTTP_400_BAD_REQUEST)
        clear_session(session_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ChatView(APIView):
    def post(self, request):
        serializer = ChatRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        session_id = serializer.validated_data["session_id"].strip()
        message = serializer.validated_data["message"].strip()
        if not SESSION_ID_RE.fullmatch(session_id):
            return Response({"detail": "Invalid session id."}, status=status.HTTP_400_BAD_REQUEST)
        if not message:
            return Response({"detail": "Enter a question first."}, status=status.HTTP_400_BAD_REQUEST)

        if not os.environ.get("OPENAI_API_KEY", "").strip():
            return Response({"detail": LLM_KEY_REQUIRED}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

        create_session(session_id)
        recent = read_messages(session_id, limit=12)
        sources = retrieve(message, recent)
        try:
            answer = answer_question(message, sources, recent)
        except LLMServiceError as error:
            return Response({"detail": str(error)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        add_message(session_id, "user", message)
        public_sources = [
            {key: section[key] for key in ("number", "title", "chapter", "page", "pdf_page")}
            for section in sources
        ] if answer != UNAVAILABLE else []
        saved = add_message(session_id, "assistant", answer, public_sources)
        return Response(
            {
                "session_id": session_id,
                "message": {
                    "id": saved["id"],
                    "role": "assistant",
                    "content": answer,
                    "sources": public_sources,
                    "created_at": saved["created_at"],
                },
            },
            status=status.HTTP_200_OK,
        )
