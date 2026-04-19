from rest_framework import serializers
from django.contrib.auth.models import User
from .models import Message, FileTransfer, UserProfile, Contact


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ['id', 'username', 'email']


class UserProfileSerializer(serializers.ModelSerializer):
    user = UserSerializer()

    class Meta:
        model = UserProfile
        fields = ['user', 'public_key', 'created_at', 'updated_at']


class MessageSerializer(serializers.ModelSerializer):
    sender_username = serializers.CharField(source='sender.username', read_only=True)
    recipient_username = serializers.CharField(source='recipient.username', read_only=True)

    class Meta:
        model = Message
        fields = [
            'id', 'sender', 'sender_username', 'recipient', 'recipient_username',
            'encrypted_content', 'encrypted_key', 'iv', 'is_read', 'created_at', 'expires_at'
        ]
        read_only_fields = ['id', 'created_at', 'expires_at']


class FileTransferSerializer(serializers.ModelSerializer):
    sender_username = serializers.CharField(source='sender.username', read_only=True)
    recipient_username = serializers.CharField(source='recipient.username', read_only=True)

    class Meta:
        model = FileTransfer
        fields = [
            'id', 'sender', 'sender_username', 'recipient', 'recipient_username',
            'file_name', 'file_size', 'encrypted_key', 'iv', 'is_downloaded',
            'created_at', 'expires_at'
        ]
        read_only_fields = ['id', 'created_at', 'expires_at', 'encrypted_file']


class ContactSerializer(serializers.ModelSerializer):
    contact_user_username = serializers.CharField(source='contact_user.username', read_only=True)

    class Meta:
        model = Contact
        fields = ['id', 'contact_user', 'contact_user_username', 'encrypted_shared_secret']
