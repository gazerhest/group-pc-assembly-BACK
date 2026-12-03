import logging

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.permissions import AllowAny

from .models import Build, Category, Manufacturer, Part, Review
from .permissions import IsAdminOrReadOnly, IsAuthorOrAdminOrReadOnly, IsBuildAccessAllowed
from .serializers import (
    BuildCompareSerializer,
    BuildItemSerializer,
    BuildListSerializer,
    BuildSerializer,
    CategorySerializer,
    ManufacturerSerializer,
    PartCompareSerializer,
    PartSerializer,
    ReviewSerializer
)
from .services import check_build_compatibility, get_compatible_parts, recalc_part_rat
from django.db.models import ProtectedError, Q

logger = logging.getLogger(__name__)


def error_response(message, status_code, details=None):
    data = {'error': message}
    if details:
        data['details'] = details
    return Response(data, status=status_code)


def paginate_items(items, request, default_limit=12, max_limit=100):
    raw_page = request.query_params.get('page')
    raw_limit = request.query_params.get('limit')
    try:
        page = int(raw_page) if raw_page not in (None, '') else 1
        limit = int(raw_limit) if raw_limit not in (None, '') else default_limit
    except ValueError:
        return None, error_response(
            'Query parameters page and limit must be integers.',
            status.HTTP_400_BAD_REQUEST,
        )

    if page < 1 or limit < 1 or limit > max_limit:
        return None, error_response(
            f'Query parameter page must be >= 1 and limit must be between 1 and {max_limit}.',
            status.HTTP_400_BAD_REQUEST,
        )

    total_items = len(items) if isinstance(items, list) else items.count()
    total_pages = (total_items + limit - 1) // limit
    start = (page - 1) * limit
    end = start + limit

    return {
        'page': page,
        'limit': limit,
        'total_items': total_items,
        'total_pages': total_pages,
        'items': items[start:end],
    }, None


def paginated_response(page_data, serialized_data, extra=None):
    body = {}
    if extra:
        body.update(extra)
    body.update(
        {
            'page': page_data['page'],
            'limit': page_data['limit'],
            'total_items': page_data['total_items'],
            'total_pages': page_data['total_pages'],
            'data': serialized_data,
        }
    )
    return Response(body, status=status.HTTP_200_OK)


class CategoryList(APIView):
    permission_classes = [IsAdminOrReadOnly]

    def get(self, request):
        categories = Category.objects.all().order_by('name')
        serializer = CategorySerializer(categories, many=True)
        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        serializer = CategorySerializer(data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(
                serializer.data,
                status=status.HTTP_201_CREATED,
            )
        return error_response('Invalid data for category creation.', status.HTTP_400_BAD_REQUEST, details=serializer.errors)


class CategoryDetail(APIView):
    permission_classes = [IsAdminOrReadOnly]

    def get_object(self, pk):
        try:
            return Category.objects.get(pk=pk)
        except Category.DoesNotExist:
            return None

    def get(self, request, pk):
        category = self.get_object(pk)
        if category is None:
            return error_response(f'Category with ID {pk} not found.', status.HTTP_404_NOT_FOUND)
        serializer = CategorySerializer(category)
        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )

    def put(self, request, pk):
        category = self.get_object(pk)
        if category is None:
            return error_response(f'Category with ID {pk} not found.', status.HTTP_404_NOT_FOUND)
        serializer = CategorySerializer(category, data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(
                serializer.data,
                status=status.HTTP_200_OK,
            )
        return error_response(
            'Invalid data for category update.',
            status.HTTP_400_BAD_REQUEST,
            details=serializer.errors
        )
        
    def delete(self, request, pk):
        category = self.get_object(pk)
        if category is None:
            return error_response(f'Category with ID {pk} not found.', status.HTTP_404_NOT_FOUND)

        parts_count = category.parts.count()
        if parts_count > 0:
            return error_response(
                f"Cannot delete category '{category.name}' because it has {parts_count} related part(s).",
                status.HTTP_409_CONFLICT,
            )
        category.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ManufacturerList(APIView):
    permission_classes = [IsAdminOrReadOnly]

    def get(self, request):
        manufacturers = Manufacturer.objects.all().order_by('name')
        serializer = ManufacturerSerializer(manufacturers, many=True)
        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        serializer = ManufacturerSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(
                serializer.data,
                status=status.HTTP_201_CREATED,
            )
        return error_response(
            'Invalid data for manufacturer creation.',
            status.HTTP_400_BAD_REQUEST,
            details=serializer.errors
        )
        

class ManufacturerDetail(APIView):
    permission_classes = [IsAdminOrReadOnly]

    def get_object(self, pk):
        try:
            return Manufacturer.objects.get(pk=pk)
        except Manufacturer.DoesNotExist:
            return None

    def get(self, request, pk):
        manufacturer = self.get_object(pk)
        if manufacturer is None:
            return error_response(f'Manufacturer with ID {pk} not found.', status.HTTP_404_NOT_FOUND)
        serializer = ManufacturerSerializer(manufacturer)
        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )

    def put(self, request, pk):
        manufacturer = self.get_object(pk)
        if manufacturer is None:
            return error_response(f'Manufacturer with ID {pk} not found.', status.HTTP_404_NOT_FOUND)
        serializer = ManufacturerSerializer(manufacturer, data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(
                serializer.data,
                status=status.HTTP_200_OK,
            )
        return error_response(
            'Invalid data for manufacturer update.',
            status.HTTP_400_BAD_REQUEST,
            details=serializer.errors
        )
        

    def delete(self, request, pk):
        manufacturer = self.get_object(pk)
        if manufacturer is None:
            return error_response(f'Manufacturer with ID {pk} not found.', status.HTTP_404_NOT_FOUND)

        parts_count = manufacturer.parts.count()
        if parts_count > 0:
            return error_response(
                f"Cannot delete manufacturer '{manufacturer.name}' because it has {parts_count} related part(s).",
                status.HTTP_409_CONFLICT,
            )
        manufacturer.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class PartList(APIView):
    permission_classes = [IsAdminOrReadOnly]

    def get(self, request):
        parts = Part.objects.select_related('category', 'manufacturer').all()

        category_id = request.query_params.get('category')
        manufacturer_id = request.query_params.get('manufacturer')
        search = request.query_params.get('search')
        ordering = request.query_params.get('ordering')

        logger.debug(
            f"Listing parts (category={category_id}, manufacturer={manufacturer_id}, search={search})"
        )
        try:
            if category_id:
                parts = parts.filter(category_id=category_id)
            if manufacturer_id:
                parts = parts.filter(manufacturer_id=manufacturer_id)
            if search:
                parts = parts.filter(title__icontains=search)
        except ValueError:
            logger.error(
                f"Invalid filter query for parts: category={category_id}, manufacturer={manufacturer_id}"
            )
            return error_response('Not correct search query.', status.HTTP_400_BAD_REQUEST)

        allowed_ordering = ['price', '-price', 'rating', '-rating', 'title', '-created_at']
        if ordering in allowed_ordering:
            parts = parts.order_by(ordering, 'id')
        else:
            parts = parts.order_by('id')

        page_data, error = paginate_items(parts, request)
        if error is not None:
            return error

        serializer = PartSerializer(page_data['items'], many=True)
        return paginated_response(page_data, serializer.data)

    def post(self, request):
        serializer = PartSerializer(data=request.data)
        if serializer.is_valid():
            part = serializer.save()
            logger.info(
                f"Part created: id={part.id}, title={part.title}, user_id={request.user.id}"
            )
            return Response(
                PartSerializer(part).data,
                status=status.HTTP_201_CREATED,
            )
        logger.warning(
            f"Part creation validation failed: user_id={request.user.id}, fields={list(serializer.errors.keys())}"
        )
        return error_response(
            'Invalid data for part creation.',
            status.HTTP_400_BAD_REQUEST,
            details=serializer.errors
        )
        

class PartDetail(APIView):
    permission_classes = [IsAdminOrReadOnly]

    def get_object(self, pk):
        try:
            return Part.objects.get(pk=pk)
        except Part.DoesNotExist:
            return None

    def get(self, request, pk):
        part = self.get_object(pk)
        if part is None:
            logger.warning(f"Part not found: id={pk}")
            return error_response(f'Part with ID {pk} not found.', status.HTTP_404_NOT_FOUND)
        serializer = PartSerializer(part)
        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )

    def put(self, request, pk):
        part = self.get_object(pk)
        if part is None:
            logger.warning(f"Part not found for update: id={pk}")
            return error_response(f'Part with ID {pk} not found.', status.HTTP_404_NOT_FOUND)
        serializer = PartSerializer(part, data=request.data)
        if serializer.is_valid():
            upd_part = serializer.save()
            logger.info(f"Part updated: id={upd_part.id}, user_id={request.user.id}")
            return Response(
                PartSerializer(upd_part).data,
                status=status.HTTP_200_OK,
            )
        logger.warning(
            f"Part update validation failed: id={pk}, user_id={request.user.id}, fields={list(serializer.errors.keys())}"
        )
        return error_response(
            'Invalid data for part update.',
            status.HTTP_400_BAD_REQUEST,
            details=serializer.errors
        )
        

    def patch(self, request, pk):
        part = self.get_object(pk)
        if part is None:
            logger.warning(f"Part not found for partial update: id={pk}")
            return error_response(f'Part with ID {pk} not found.', status.HTTP_404_NOT_FOUND)
        serializer = PartSerializer(part, data=request.data, partial=True)
        if serializer.is_valid():
            upd_part = serializer.save()
            logger.info(
                f"Part partially updated: id={upd_part.id}, user_id={request.user.id}"
            )
            return Response(
                PartSerializer(upd_part).data,
                status=status.HTTP_200_OK,
            )
        logger.warning(
            f"Part partial update validation failed: id={pk}, user_id={request.user.id}, fields={list(serializer.errors.keys())}"
        )
        return error_response(
            'Invalid data for part update.',
            status.HTTP_400_BAD_REQUEST,
            details=serializer.errors
        )
        

    def delete(self, request, pk):
        part = self.get_object(pk)
        if part is None:
            logger.warning(f"Part not found for deletion: id={pk}")
            return error_response(f'Part with ID {pk} not found.', status.HTTP_404_NOT_FOUND)
        try:
            part.delete()
            logger.info(f"Part deleted: id={pk}, user_id={request.user.id}")
            return Response(status=status.HTTP_204_NO_CONTENT)
        except ProtectedError:
            logger.warning(
                f"Part deletion blocked by protected relation: id={pk}, user_id={request.user.id}"
            )
            return error_response(
                f"cannot del part {part.title}, cuz it used in existing user builds",
                status.HTTP_409_CONFLICT
            )


class PartCompare(APIView):
    permission_classes = [AllowAny]
    def get(self, request):
        ids_param = request.query_params.get('ids', '')
        if not ids_param:
            return error_response('Query parameter ids is required.', status.HTTP_400_BAD_REQUEST)

        try:
            part_ids = [int(item.strip()) for item in ids_param.split(',') if item.strip()]
        except ValueError:
            return error_response('Part IDs must be integers.', status.HTTP_400_BAD_REQUEST)

        parts = Part.objects.select_related('category', 'manufacturer').filter(id__in=part_ids)
        if not parts.exists():
            return error_response('No parts found for the given IDs', status.HTTP_404_NOT_FOUND)
        category_ids = set(parts.values_list('category_id', flat=True))
        if len(category_ids) > 1:
            return error_response("selected for comparison parts must belong to the same category", status.HTTP_400_BAD_REQUEST)
        serializer = PartCompareSerializer(parts, many=True)
        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )


class PartReviewList(APIView):
    permission_classes = [IsAuthorOrAdminOrReadOnly]

    def get(self, request, pk):
        try:
            part = Part.objects.get(pk=pk)
        except Part.DoesNotExist:
            return error_response(f'Part with ID {pk} not found.', status.HTTP_404_NOT_FOUND)

        reviews = part.reviews.select_related('author').all().order_by('-created_at', '-id')
        page_data, error = paginate_items(reviews, request)
        if error is not None:
            return error

        serializer = ReviewSerializer(page_data['items'], many=True)
        return paginated_response(page_data, serializer.data)

    def post(self, request, pk):
        try:
            part = Part.objects.get(pk=pk)
        except Part.DoesNotExist:
            return error_response(f'Part with ID {pk} not found.', status.HTTP_404_NOT_FOUND)

        serializer = ReviewSerializer(data=request.data)
        if serializer.is_valid():
            review = serializer.save(part=part, author=request.user)
            recalc_part_rat(part)
            logger.info(
                f"Review created: id={review.id}, part_id={part.id}, user_id={request.user.id}"
            )
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        logger.warning(
            f"Review creation validation failed: part_id={part.id}, user_id={request.user.id}, fields={list(serializer.errors.keys())}"
        )
        return error_response(
            'Invalid data for review creation.',
            status.HTTP_400_BAD_REQUEST,
            details=serializer.errors
        )


class PartReviewDetail(APIView):
    permission_classes = [IsAuthorOrAdminOrReadOnly]

    def get_object(self, pk):
        try:
            return Review.objects.select_related('part', 'author').get(pk=pk)
        except Review.DoesNotExist:
            return None

    def delete(self, request, pk):
        review = self.get_object(pk)
        if review is None:
            logger.warning(f"Review not found for deletion: id={pk}")
            return error_response(f'Review with ID {pk} not found.', status.HTTP_404_NOT_FOUND)
        self.check_object_permissions(request, review)
        part = review.part
        review.delete()
        recalc_part_rat(part)
        logger.info(f"Review deleted: id={pk}, part_id={part.id}, user_id={request.user.id}")
        return Response(status=status.HTTP_204_NO_CONTENT)


class BuildList(APIView):
    permission_classes = [IsBuildAccessAllowed]

    def get(self, request):
        builds = Build.objects.select_related('author').all().order_by('-created_at', '-id')
        if request.user.is_authenticated:
            if not request.user.is_staff:
                builds = builds.filter(Q(is_public=True) | Q(author=request.user))
        else:
            builds = builds.filter(is_public=True)

        user_id = request.query_params.get('user_id')
        if user_id:
            try:
                builds = builds.filter(author_id=int(user_id))
            except ValueError:
                return error_response('user_id must be an integer.', status.HTTP_400_BAD_REQUEST)
        page_data, error = paginate_items(builds, request)
        if error is not None:
            return error

        serializer = BuildListSerializer(page_data['items'], many=True)
        return paginated_response(page_data, serializer.data)

    def post(self, request):
        serializer = BuildSerializer(data=request.data)
        if serializer.is_valid():
            build = serializer.save(author=request.user)
            logger.info(f"Build created: id={build.id}, user_id={request.user.id}")
            return Response(
                BuildSerializer(build).data,
                status=status.HTTP_201_CREATED,
            )
        logger.warning(
            f"Build creation validation failed: user_id={request.user.id}, fields={list(serializer.errors.keys())}"
        )
        return error_response(
            'Invalid data for build creation.',
            status.HTTP_400_BAD_REQUEST,
            details=serializer.errors
        )
        

class BuildDetail(APIView):
    permission_classes = [IsBuildAccessAllowed]

    def get_object(self, pk):
        try:
            return Build.objects.get(pk=pk)
        except Build.DoesNotExist:
            return None

    def get(self, request, pk):
        build = self.get_object(pk)
        if build is None:
            return error_response(f'Build with ID {pk} not found.', status.HTTP_404_NOT_FOUND)
        self.check_object_permissions(request, build)
        serializer = BuildSerializer(build)
        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )

    def put(self, request, pk):
        build = self.get_object(pk)
        if build is None:
            logger.warning(f"Build not found for update: id={pk}")
            return error_response(f'Build with ID {pk} not found.', status.HTTP_404_NOT_FOUND)
        self.check_object_permissions(request, build)
        serializer = BuildSerializer(build, data=request.data)
        if serializer.is_valid():
            upd_build = serializer.save()
            logger.info(f"Build updated: id={upd_build.id}, user_id={request.user.id}")
            return Response(
                BuildSerializer(upd_build).data,
                status=status.HTTP_200_OK,
            )
        logger.warning(
            f"Build update validation failed: id={pk}, user_id={request.user.id}, fields={list(serializer.errors.keys())}"
        )
        return error_response(
            'Invalid data for build update.',
            status.HTTP_400_BAD_REQUEST,
            details=serializer.errors
        )
        
    def patch(self, request, pk):
        build = self.get_object(pk)
        if build is None:
            logger.warning(f"Build not found for partial update: id={pk}")
            return error_response(f'Build with ID {pk} not found.', status.HTTP_404_NOT_FOUND)
        self.check_object_permissions(request, build)
        serializer = BuildSerializer(build, data=request.data, partial=True)
        if serializer.is_valid():
            upd_build = serializer.save()
            logger.info(
                f"Build partially updated: id={upd_build.id}, user_id={request.user.id}"
            )
            return Response(
                BuildSerializer(upd_build).data,
                status=status.HTTP_200_OK,
            )
        logger.warning(
            f"Build partial update validation failed: id={pk}, user_id={request.user.id}, fields={list(serializer.errors.keys())}"
        )
        return error_response(
            'Invalid data for build update.',
            status.HTTP_400_BAD_REQUEST,
            details=serializer.errors
        )
        
    def delete(self, request, pk):
        build = self.get_object(pk)
        if build is None:
            logger.warning(f"Build not found for deletion: id={pk}")
            return error_response(f'Build with ID {pk} not found.', status.HTTP_404_NOT_FOUND)
        self.check_object_permissions(request, build)
        build.delete()
        logger.info(f"Build deleted: id={pk}, user_id={request.user.id}")
        return Response(status=status.HTTP_204_NO_CONTENT)


class BuildCompare(APIView):
    permission_classes = [AllowAny]
    
    def get(self, request):
        ids_param = request.query_params.get('ids', '')
        if not ids_param:
            return error_response('Query parameter ids is required.', status.HTTP_400_BAD_REQUEST)

        try:
            build_ids = [int(item.strip()) for item in ids_param.split(',') if item.strip()]
        except ValueError:
            return error_response('Build IDs must be integers.', status.HTTP_400_BAD_REQUEST)

        builds = Build.objects.select_related('author').filter(id__in=build_ids)
        if request.user.is_authenticated:
            if not request.user.is_staff:
                builds = builds.filter(Q(is_public=True) | Q(author=request.user))
        else:
            builds = builds.filter(is_public=True)
        serializer = BuildCompareSerializer(builds, many=True)
        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )


class BuildShare(APIView):
    permission_classes = [AllowAny]
    def get(self, request, share_token):
        try:
            build = Build.objects.select_related('author').prefetch_related('items__part__category').get(share_token=share_token)
        except Build.DoesNotExist:
            return error_response('Shared build not found.', status.HTTP_404_NOT_FOUND)
        serializer= BuildSerializer(build)
        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )


class CompatiblePartsList(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        category_param = request.query_params.get('category', '').strip()
        if not category_param:
            return error_response('Query parameter category is required.', status.HTTP_400_BAD_REQUEST)

        if category_param.isdigit():
            category = Category.objects.filter(id=int(category_param)).first()
        else:
            category = Category.objects.filter(name__iexact=category_param).first()

        if category is None:
            return error_response(f"Category '{category_param}' not found.", status.HTTP_404_NOT_FOUND)

        selected_param = request.query_params.get('selected_ids', '').strip()
        selected_items = []
        if selected_param:
            try:
                selected_ids = [int(item.strip()) for item in selected_param.split(',') if item.strip()]
            except ValueError:
                return error_response('selected_ids must be comma-separated integers.', status.HTTP_400_BAD_REQUEST)

            counts = {}
            for pid in selected_ids:
                counts[pid] = counts.get(pid, 0) + 1

            selected_parts = list(
                Part.objects.select_related('category', 'manufacturer').filter(id__in=counts.keys())
            )
            if len(selected_parts) != len(counts):
                return error_response('One or more selected parts were not found.', status.HTTP_404_NOT_FOUND)

            selected_items = [{'part': part, 'quantity': counts[part.id]} for part in selected_parts]

        candidates = Part.objects.select_related('category', 'manufacturer').filter(category=category)
        search = request.query_params.get('search')
        if search:
            candidates = candidates.filter(title__icontains=search)

        ordering = request.query_params.get('ordering')
        allowed_ordering = ['price', '-price', 'rating', '-rating', 'title', '-created_at']
        if ordering in allowed_ordering:
            candidates = candidates.order_by(ordering, 'id')
        else:
            candidates = candidates.order_by('id')

        compatible_parts = get_compatible_parts(selected_items, candidates)

        page_data, error = paginate_items(compatible_parts, request)
        if error is not None:
            return error

        serializer = PartSerializer(page_data['items'], many=True)
        return paginated_response(page_data, serializer.data, extra={'category': category.name})


class BuildCheck(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        if not isinstance(request.data, dict):
            return error_response(
                'Request body must be a JSON object.',
                status.HTTP_400_BAD_REQUEST,
            )

        items_data = request.data.get('items')
        if not isinstance(items_data, list) or len(items_data) == 0:
            return error_response(
                'Field items must be a non-empty list.',
                status.HTTP_400_BAD_REQUEST,
            )

        serializer = BuildItemSerializer(data=items_data, many=True)
        if not serializer.is_valid():
            return error_response(
                'Invalid items data for build check.',
                status.HTTP_400_BAD_REQUEST,
                details=serializer.errors,
            )

        result = check_build_compatibility(serializer.validated_data)
        return Response(result, status=status.HTTP_200_OK)
