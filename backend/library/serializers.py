import os
import re

from rest_framework import serializers

from common.protected_media import ProtectedFilesMixin

from .models import LibraryItem

TAGS_MAX = 8
TAG_MAX_LEN = 32


class LibraryItemSerializer(ProtectedFilesMixin, serializers.ModelSerializer):
    protected_files = ('file',)
    file_name = serializers.SerializerMethodField()
    file_size = serializers.SerializerMethodField()

    class Meta:
        model = LibraryItem
        fields = ['id', 'title', 'url', 'file', 'file_name', 'file_size', 'cover', 'kind', 'grade', 'subject', 'note',
                  'lang', 'section', 'tags', 'opens', 'updated_at']
        # `file` and `cover` are written only via LibraryItemViewSet's
        # upload-file / upload-cover (dedicated multipart actions); `opens`
        # only by the opened action.
        read_only_fields = ['updated_at', 'file', 'file_name', 'file_size', 'cover', 'opens']

    def validate_tags(self, value):
        """Topic tags: a list (or one comma-separated string) of short
        names; blanks and case-insensitive repeats dropped, at most
        TAGS_MAX of TAG_MAX_LEN characters each."""
        if isinstance(value, str):
            value = value.split(',')
        if not isinstance(value, (list, tuple)):
            raise serializers.ValidationError("Mavzular ro'yxat bo'lishi kerak")
        out, seen = [], set()
        for raw in value:
            if not isinstance(raw, str):
                raise serializers.ValidationError("Mavzu matn bo'lishi kerak")
            tag = re.sub(r'\s+', ' ', raw).strip(' ,#')[:TAG_MAX_LEN].strip()
            if tag and tag.casefold() not in seen:
                seen.add(tag.casefold())
                out.append(tag)
        if len(out) > TAGS_MAX:
            raise serializers.ValidationError(f"{TAGS_MAX} tadan ko'p mavzu bo'lmaydi")
        return out

    def get_file_name(self, obj):
        return os.path.basename(obj.file.name) if obj.file else None

    def get_file_size(self, obj):
        if not obj.file:
            return None
        try:
            return obj.file.size
        except (OSError, ValueError):
            return None
