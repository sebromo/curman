from rest_framework import serializers

from .models import Language, User


class UserSerializer(serializers.ModelSerializer[User]):
    class Meta:
        model = User
        fields = ["id", "username", "first_name", "last_name", "email", "preferred_language"]
        read_only_fields = fields


class SessionSerializer(serializers.Serializer[None]):
    authenticated = serializers.BooleanField()
    user = UserSerializer(allow_null=True)


class LanguageSerializer(serializers.Serializer[None]):
    preferred_language = serializers.ChoiceField(choices=Language.choices)
