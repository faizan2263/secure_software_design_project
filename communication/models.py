from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
import uuid


class UserProfile(models.Model):
    """Extended user profile with cryptographic keys"""
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    public_key = models.TextField()  # User's public key for key exchange
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user.username}'s Profile"


class Contact(models.Model):
    """Contacts between users with shared session keys"""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='contacts')
    contact_user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='contacted_by')
    encrypted_shared_secret = models.TextField()  # Encrypted shared secret for this pair
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('user', 'contact_user')

    def __str__(self):
        return f"{self.user.username} -> {self.contact_user.username}"


class Message(models.Model):
    """Encrypted messages with ephemeral storage"""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    sender = models.ForeignKey(User, on_delete=models.CASCADE, related_name='sent_messages')
    recipient = models.ForeignKey(User, on_delete=models.CASCADE, related_name='received_messages')
    encrypted_content = models.TextField()  # AES-GCM encrypted message
    encrypted_key = models.TextField()  # Encrypted with recipient's public key
    iv = models.CharField(max_length=255)  # Initialization vector
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()

    def is_expired(self):
        return timezone.now() > self.expires_at

    def __str__(self):
        return f"Message from {self.sender.username} to {self.recipient.username}"


class FileTransfer(models.Model):
    """Encrypted file transfers with ephemeral storage"""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    sender = models.ForeignKey(User, on_delete=models.CASCADE, related_name='sent_files')
    recipient = models.ForeignKey(User, on_delete=models.CASCADE, related_name='received_files')
    file_name = models.CharField(max_length=255)
    encrypted_file = models.BinaryField()  # Encrypted file content
    encrypted_key = models.TextField()  # Encrypted with recipient's public key
    file_size = models.BigIntegerField()
    iv = models.CharField(max_length=255)  # Initialization vector
    is_downloaded = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()

    def is_expired(self):
        return timezone.now() > self.expires_at

    def __str__(self):
        return f"File {self.file_name} from {self.sender.username} to {self.recipient.username}"


class SessionToken(models.Model):
    """Temporary session tokens for encrypted communication"""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='session_tokens')
    token = models.CharField(max_length=255, unique=True)
    encrypted_data = models.TextField()
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    def is_valid(self):
        return timezone.now() < self.expires_at

    def __str__(self):
        return f"Session Token for {self.user.username}"
