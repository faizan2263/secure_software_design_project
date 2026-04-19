from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from rest_framework.permissions import AllowAny, IsAuthenticated
from django.contrib.auth.models import User
from django.utils import timezone
from datetime import timedelta
from django.conf import settings
import logging

from .models import Message, FileTransfer, UserProfile, Contact
from .serializers import (
    MessageSerializer, FileTransferSerializer, UserProfileSerializer,
    ContactSerializer, UserSerializer
)

logger = logging.getLogger(__name__)


class RegisterView(APIView):
    """User registration endpoint"""
    permission_classes = [AllowAny]

    def post(self, request):
        username = request.data.get('username')
        email = request.data.get('email')
        password = request.data.get('password')
        public_key = request.data.get('public_key')

        if not all([username, email, password, public_key]):
            return Response(
                {'error': 'Missing required fields'},
                status=status.HTTP_400_BAD_REQUEST
            )

        if User.objects.filter(username=username).exists():
            return Response(
                {'error': 'Username already exists'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            user = User.objects.create_user(
                username=username,
                email=email,
                password=password
            )
            UserProfile.objects.create(user=user, public_key=public_key)
            return Response(
                {'message': 'User registered successfully', 'user_id': user.id},
                status=status.HTTP_201_CREATED
            )
        except Exception as e:
            logger.error(f"Registration error: {str(e)}")
            return Response(
                {'error': str(e)},
                status=status.HTTP_400_BAD_REQUEST
            )


class CustomTokenObtainPairView(TokenObtainPairView):
    """Custom JWT token endpoint"""
    permission_classes = [AllowAny]

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        if response.status_code == 200:
            user = User.objects.get(username=request.data.get('username'))
            response.data['user_id'] = user.id
            response.data['username'] = user.username
        return response


class UserProfileViewSet(viewsets.ModelViewSet):
    """User profile management"""
    queryset = UserProfile.objects.all()
    serializer_class = UserProfileSerializer
    permission_classes = [IsAuthenticated]

    @action(detail=False, methods=['get'])
    def me(self, request):
        """Get current user's profile"""
        try:
            profile = UserProfile.objects.get(user=request.user)
            serializer = self.get_serializer(profile)
            return Response(serializer.data)
        except UserProfile.DoesNotExist:
            return Response(
                {'error': 'Profile not found'},
                status=status.HTTP_404_NOT_FOUND
            )

    @action(detail=False, methods=['get'])
    def search(self, request):
        """Search for users by username"""
        query = request.query_params.get('q', '')
        if len(query) < 3:
            return Response(
                {'error': 'Search query must be at least 3 characters'},
                status=status.HTTP_400_BAD_REQUEST
            )

        users = User.objects.filter(
            username__icontains=query
        ).exclude(id=request.user.id)[:10]

        serializer = UserSerializer(users, many=True)
        return Response(serializer.data)


class MessageViewSet(viewsets.ModelViewSet):
    """Message management with encryption"""
    serializer_class = MessageSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        return Message.objects.filter(recipient=user).order_by('-created_at')

    def create(self, request):
        """Send an encrypted message"""
        recipient_id = request.data.get('recipient')
        encrypted_content = request.data.get('encrypted_content')
        encrypted_key = request.data.get('encrypted_key')
        iv = request.data.get('iv')

        if not all([recipient_id, encrypted_content, encrypted_key, iv]):
            return Response(
                {'error': 'Missing required fields'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            recipient = User.objects.get(id=recipient_id)
        except User.DoesNotExist:
            return Response(
                {'error': 'Recipient not found'},
                status=status.HTTP_404_NOT_FOUND
            )

        expires_at = timezone.now() + timedelta(seconds=settings.MESSAGE_EXPIRY_TIME)

        message = Message.objects.create(
            sender=request.user,
            recipient=recipient,
            encrypted_content=encrypted_content,
            encrypted_key=encrypted_key,
            iv=iv,
            expires_at=expires_at
        )

        serializer = self.get_serializer(message)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(detail='pk', methods=['post'])
    def mark_as_read(self, request, pk=None):
        """Mark a message as read and schedule deletion"""
        try:
            message = Message.objects.get(id=pk, recipient=request.user)
            message.is_read = True
            message.save()

            # Schedule immediate deletion after reading
            message.delete()

            return Response({'message': 'Message read and deleted'})
        except Message.DoesNotExist:
            return Response(
                {'error': 'Message not found'},
                status=status.HTTP_404_NOT_FOUND
            )


class FileTransferViewSet(viewsets.ModelViewSet):
    """File transfer management with encryption"""
    serializer_class = FileTransferSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        return FileTransfer.objects.filter(recipient=user).order_by('-created_at')

    def create(self, request):
        """Send an encrypted file"""
        recipient_id = request.data.get('recipient')
        file_name = request.data.get('file_name')
        encrypted_key = request.data.get('encrypted_key')
        iv = request.data.get('iv')
        file_data = request.FILES.get('file')

        if not all([recipient_id, file_name, encrypted_key, iv, file_data]):
            return Response(
                {'error': 'Missing required fields'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            recipient = User.objects.get(id=recipient_id)
        except User.DoesNotExist:
            return Response(
                {'error': 'Recipient not found'},
                status=status.HTTP_404_NOT_FOUND
            )

        expires_at = timezone.now() + timedelta(seconds=settings.FILE_EXPIRY_TIME)

        file_transfer = FileTransfer.objects.create(
            sender=request.user,
            recipient=recipient,
            file_name=file_name,
            encrypted_file=file_data.read(),
            encrypted_key=encrypted_key,
            file_size=file_data.size,
            iv=iv,
            expires_at=expires_at
        )

        serializer = self.get_serializer(file_transfer)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(detail='pk', methods=['get'])
    def download(self, request, pk=None):
        """Download encrypted file and mark for deletion"""
        try:
            file_transfer = FileTransfer.objects.get(id=pk, recipient=request.user)
            file_transfer.is_downloaded = True
            file_transfer.save()

            # Schedule immediate deletion after download
            response_data = {
                'id': str(file_transfer.id),
                'file_name': file_transfer.file_name,
                'encrypted_file': file_transfer.encrypted_file.hex(),
                'encrypted_key': file_transfer.encrypted_key,
                'iv': file_transfer.iv,
            }

            file_transfer.delete()
            return Response(response_data)
        except FileTransfer.DoesNotExist:
            return Response(
                {'error': 'File not found'},
                status=status.HTTP_404_NOT_FOUND
            )


class ContactViewSet(viewsets.ModelViewSet):
    """Contact and key exchange management"""
    serializer_class = ContactSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Contact.objects.filter(user=self.request.user)

    def create(self, request):
        """Create or update a contact with encrypted shared secret"""
        contact_user_id = request.data.get('contact_user')
        encrypted_shared_secret = request.data.get('encrypted_shared_secret')

        if not all([contact_user_id, encrypted_shared_secret]):
            return Response(
                {'error': 'Missing required fields'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            contact_user = User.objects.get(id=contact_user_id)
        except User.DoesNotExist:
            return Response(
                {'error': 'Contact user not found'},
                status=status.HTTP_404_NOT_FOUND
            )

        contact, created = Contact.objects.get_or_create(
            user=request.user,
            contact_user=contact_user,
            defaults={'encrypted_shared_secret': encrypted_shared_secret}
        )

        if not created:
            contact.encrypted_shared_secret = encrypted_shared_secret
            contact.save()

        serializer = self.get_serializer(contact)
        return Response(
            serializer.data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK
        )
