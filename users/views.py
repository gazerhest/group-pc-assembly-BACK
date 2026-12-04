import logging

from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView
from .serializers import CustomTokenObtainPairSerializer, UserRegisterSerializer, UserSerializer

logger = logging.getLogger(__name__)

def error_response(message, status_code, details=None):
    data = {'error': message}
    if details:
        data['details'] = details
    return Response(data, status=status_code)


class RegisterView(APIView):
    permission_classes = [AllowAny]
    def post(self, request):
        serializer = UserRegisterSerializer(data=request.data)
        if serializer.is_valid():
            user = serializer.save()
            refresh = CustomTokenObtainPairSerializer.get_token(user)
            logger.info(f"User registered: id={user.id}")
            return Response(
                {
                    'user': UserSerializer(user).data,
                    'refresh': str(refresh),
                    'access': str(refresh.access_token),
                },
                status=status.HTTP_201_CREATED,
            )
        logger.warning(
            f"User registration validation failed: fields={list(serializer.errors.keys())}"
        )
        return error_response(
            'Invalid data for registration.',
            status.HTTP_400_BAD_REQUEST,
            details=serializer.errors,
        )


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not isinstance(request.data, dict):
            return error_response('Invalid request body.', status.HTTP_400_BAD_REQUEST)
        refresh_token = request.data.get('refresh')
        if not refresh_token or not isinstance(refresh_token, str):
            return error_response(
                'Refresh token is required for logout.',
                status.HTTP_400_BAD_REQUEST,
                details={'refresh': ['This field is required.']},
            )
        try:
            token = RefreshToken(refresh_token)
            if str(token.get('user_id')) != str(request.user.id):
                logger.warning(
                    f"Logout rejected: token user mismatch for user_id={request.user.id}"
                )
                return error_response(
                    'This refresh token does not belong to the authenticated user.',
                    status.HTTP_403_FORBIDDEN,
                )
            token.blacklist()
            logger.info(f"User logged out: user_id={request.user.id}")
            return Response({'message': 'Successfully logged out.'}, status=status.HTTP_200_OK)
        except TokenError:
            logger.warning(f"Logout failed: invalid or expired token for user_id={request.user.id}")
            return error_response(
                'Invalid or expired refresh token.',
                status.HTTP_400_BAD_REQUEST,
            )


class LoginView(TokenObtainPairView):
    serializer_class = CustomTokenObtainPairSerializer