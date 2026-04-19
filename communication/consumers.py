from channels.generic.websocket import AsyncWebsocketConsumer
from channels.db import database_sync_to_async
from django.contrib.auth.models import User
from rest_framework_simplejwt.tokens import AccessToken
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
import json
import logging

logger = logging.getLogger(__name__)


@database_sync_to_async
def get_user_from_token(token_str):
    """Get user from JWT token"""
    try:
        token = AccessToken(token_str)
        user_id = token.get('user_id')
        return User.objects.get(id=user_id)
    except (InvalidToken, TokenError, User.DoesNotExist):
        return None


class MessageConsumer(AsyncWebsocketConsumer):
    """WebSocket consumer for real-time encrypted message relay"""

    def __init__(self, *args, **kwargs):
        """Initialize consumer with default values"""
        super().__init__(*args, **kwargs)
        self.user_group_name = None

    async def connect(self):
        """Handle WebSocket connection"""
        # Try to get user from JWT token in query string
        query_string = self.scope.get('query_string', b'').decode()
        token = None
        
        # Parse token from query string: ?token=<jwt_token>
        if 'token=' in query_string:
            token = query_string.split('token=')[1].split('&')[0]
            logger.info(f"Token extracted from query string: {token[:20]}...")
        
        if token:
            self.user = await get_user_from_token(token)
            if self.user:
                logger.info(f"User authenticated from token: {self.user.username}")
            else:
                logger.warning(f"Failed to authenticate user from token")
        else:
            self.user = self.scope.get("user")
            logger.info(f"Fallback to session user: {self.user}")
        
        if not self.user or not self.user.is_authenticated:
            logger.warning(f"Connection rejected - user not authenticated")
            await self.close()
            return

        # Create a unique group for user's incoming messages
        self.user_group_name = f'user_{self.user.id}'
        await self.channel_layer.group_add(
            self.user_group_name,
            self.channel_name
        )
        await self.accept()
        logger.info(f"User {self.user.username} connected via WebSocket")

    async def disconnect(self, close_code):
        """Handle WebSocket disconnection"""
        if self.user_group_name:
            await self.channel_layer.group_discard(
                self.user_group_name,
                self.channel_name
            )
        if hasattr(self, 'user') and self.user and self.user.is_authenticated:
            logger.info(f"User {self.user.username} disconnected")

    async def receive(self, text_data):
        """Receive encrypted message from client"""
        try:
            data = json.loads(text_data)
            message_type = data.get('type')

            if message_type == 'encrypt_message':
                await self.handle_message(data)
            elif message_type == 'encrypt_file':
                await self.handle_file(data)
            elif message_type == 'key_exchange':
                await self.handle_key_exchange(data)
            else:
                await self.send(text_data=json.dumps({
                    'type': 'error',
                    'message': 'Unknown message type'
                }))
        except json.JSONDecodeError:
            logger.error("Invalid JSON received")
            await self.send(text_data=json.dumps({
                'type': 'error',
                'message': 'Invalid JSON'
            }))

    async def handle_message(self, data):
        """Handle encrypted message relay"""
        recipient_id = data.get('recipient_id')
        encrypted_content = data.get('encrypted_content')
        encrypted_key = data.get('encrypted_key')
        iv = data.get('iv')

        logger.info(f"Handling message from {self.user.username} to recipient_id {recipient_id}")

        if not all([recipient_id, encrypted_content, encrypted_key, iv]):
            logger.warning(f"Missing required fields in message from {self.user.username}")
            await self.send(text_data=json.dumps({
                'type': 'error',
                'message': 'Missing required fields'
            }))
            return

        # Verify recipient exists
        recipient = await self.get_user(recipient_id)
        if not recipient:
            logger.warning(f"Recipient {recipient_id} not found")
            await self.send(text_data=json.dumps({
                'type': 'error',
                'message': 'Recipient not found'
            }))
            return

        # Relay encrypted message to recipient
        recipient_group = f'user_{recipient_id}'
        logger.info(f"Relaying message to group: {recipient_group}")
        await self.channel_layer.group_send(
            recipient_group,
            {
                'type': 'message_notification',
                'sender_id': self.user.id,
                'sender_username': self.user.username,
                'encrypted_content': encrypted_content,
                'encrypted_key': encrypted_key,
                'iv': iv,
                'timestamp': data.get('timestamp')
            }
        )

        await self.send(text_data=json.dumps({
            'type': 'message_sent',
            'message': 'Message relayed successfully'
        }))

    async def handle_file(self, data):
        """Handle encrypted file relay metadata"""
        recipient_id = data.get('recipient_id')
        file_name = data.get('file_name')
        file_size = data.get('file_size')
        encrypted_key = data.get('encrypted_key')
        iv = data.get('iv')

        if not all([recipient_id, file_name, encrypted_key, iv]):
            await self.send(text_data=json.dumps({
                'type': 'error',
                'message': 'Missing required fields'
            }))
            return

        recipient = await self.get_user(recipient_id)
        if not recipient:
            await self.send(text_data=json.dumps({
                'type': 'error',
                'message': 'Recipient not found'
            }))
            return

        # Notify recipient about incoming file
        recipient_group = f'user_{recipient_id}'
        await self.channel_layer.group_send(
            recipient_group,
            {
                'type': 'file_notification',
                'sender_id': self.user.id,
                'sender_username': self.user.username,
                'file_name': file_name,
                'file_size': file_size,
                'encrypted_key': encrypted_key,
                'iv': iv,
                'timestamp': data.get('timestamp')
            }
        )

        await self.send(text_data=json.dumps({
            'type': 'file_metadata_sent',
            'message': 'File metadata relayed successfully'
        }))

    async def handle_key_exchange(self, data):
        """Handle public key exchange"""
        recipient_id = data.get('recipient_id')
        public_key = data.get('public_key')
        encrypted_shared_secret = data.get('encrypted_shared_secret')

        if not all([recipient_id, public_key, encrypted_shared_secret]):
            await self.send(text_data=json.dumps({
                'type': 'error',
                'message': 'Missing required fields'
            }))
            return

        recipient = await self.get_user(recipient_id)
        if not recipient:
            await self.send(text_data=json.dumps({
                'type': 'error',
                'message': 'Recipient not found'
            }))
            return

        # Relay key exchange request to recipient
        recipient_group = f'user_{recipient_id}'
        await self.channel_layer.group_send(
            recipient_group,
            {
                'type': 'key_exchange_request',
                'sender_id': self.user.id,
                'sender_username': self.user.username,
                'public_key': public_key,
                'encrypted_shared_secret': encrypted_shared_secret
            }
        )

        await self.send(text_data=json.dumps({
            'type': 'key_exchange_sent',
            'message': 'Key exchange request sent'
        }))

    async def message_notification(self, event):
        """Send message notification to client"""
        await self.send(text_data=json.dumps({
            'type': 'message_received',
            'sender_id': event['sender_id'],
            'sender_username': event['sender_username'],
            'encrypted_content': event['encrypted_content'],
            'encrypted_key': event['encrypted_key'],
            'iv': event['iv'],
            'timestamp': event.get('timestamp')
        }))

    async def file_notification(self, event):
        """Send file notification to client"""
        await self.send(text_data=json.dumps({
            'type': 'file_received',
            'sender_id': event['sender_id'],
            'sender_username': event['sender_username'],
            'file_name': event['file_name'],
            'file_size': event['file_size'],
            'encrypted_key': event['encrypted_key'],
            'iv': event['iv'],
            'timestamp': event.get('timestamp')
        }))

    async def key_exchange_request(self, event):
        """Send key exchange request to client"""
        await self.send(text_data=json.dumps({
            'type': 'key_exchange_received',
            'sender_id': event['sender_id'],
            'sender_username': event['sender_username'],
            'public_key': event['public_key'],
            'encrypted_shared_secret': event['encrypted_shared_secret']
        }))

    @database_sync_to_async
    def get_user(self, user_id):
        """Get user from database"""
        try:
            return User.objects.get(id=user_id)
        except User.DoesNotExist:
            return None
