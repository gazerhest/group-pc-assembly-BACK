from rest_framework import serializers
from .currency import convert_usd_to_uah
from .models import Category, Manufacturer, Part, Review, Build, BuildItem
from .services import calc_build_metr, validate_build_compatibility
import secrets
from django.db import transaction


def _to_uah_str(usd_amount):
    uah = convert_usd_to_uah(usd_amount)
    return str(uah) if uah is not None else None

class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ['id','name', 'description']

    def validate_name(self, value):
        if not value.strip():
            raise serializers.ValidationError("categorys' name shouldn't be empty")
        return value.strip()


class ManufacturerSerializer(serializers.ModelSerializer):
    class Meta:
        model = Manufacturer
        fields = ['id', 'name', 'country', 'website', 'description']

    def validate_name(self, value):
        if not value.strip():
            raise serializers.ValidationError("manufacturers' name shouldn't be empty")
        return value.strip()

class PartSerializer(serializers.ModelSerializer):
    category = CategorySerializer(read_only=True)
    manufacturer = ManufacturerSerializer(read_only=True)
    category_id = serializers.PrimaryKeyRelatedField(
        queryset=Category.objects.all(), source='category', write_only=True
    )
    manufacturer_id = serializers.PrimaryKeyRelatedField(
        queryset=Manufacturer.objects.all(), source='manufacturer', write_only=True
    )
    price_uah = serializers.SerializerMethodField()
    
    class Meta:
        model = Part
        fields = ['id', 'title', 'category', 'manufacturer', 'price', 'price_uah', 'rating', 'specs', 'description', 'created_at', 'updated_at', 'category_id', 'manufacturer_id']
        read_only_fields = ['id', 'rating', 'created_at', 'updated_at']

    def get_price_uah(self, obj):
        return _to_uah_str(obj.price)

    def validate_price(self, value):
        if value > 0:
            return value
        raise serializers.ValidationError("price should be >0")

    # are json && specs correct
    def validate_specs(self, value):
        if not isinstance(value, dict) or len(value) == 0:
            raise serializers.ValidationError("JSON format cracked/empty")
        if 'tdp_watts' in value:
            if not isinstance(value['tdp_watts'], (int,float)) or value['tdp_watts'] < 0:
                raise serializers.ValidationError("tdp_watts should be non-negative")
        if 'power_watts' in value:
            if not isinstance(value['power_watts'], (int,float)) or value['power_watts'] < 0:
                raise serializers.ValidationError("PSUs power rating must be non-negative")
        return value


class PartCompareSerializer(serializers.ModelSerializer):
    category = serializers.CharField(source='category.name', read_only=True)
    manufacturer = serializers.CharField(source='manufacturer.name', read_only=True)
    price_uah = serializers.SerializerMethodField()

    class Meta:
        model = Part
        fields = ['id', 'title', 'category', 'manufacturer', 'price', 'price_uah', 'rating', 'specs', 'description']

    def get_price_uah(self, obj):
        return _to_uah_str(obj.price)


class ReviewSerializer(serializers.ModelSerializer):
    author = serializers.CharField(source='author.username', read_only=True)
    rating = serializers.IntegerField(min_value=1, max_value=5)
    
    class Meta:
        model = Review
        fields = ['id', 'part', 'author', 'rating', 'comment', 'created_at']
        read_only_fields = ['id', 'part', 'author', 'created_at']


class BuildItemSerializer(serializers.ModelSerializer):
    part_id = serializers.PrimaryKeyRelatedField(
        queryset=Part.objects.select_related('category').all(),
        source='part'
    )
    part_title=serializers.CharField(source='part.title', read_only=True)
    category = serializers.CharField(source='part.category.name', read_only=True)
    unit_price = serializers.DecimalField(source='part.price', max_digits=10, decimal_places=2, read_only=True)
    unit_price_uah = serializers.SerializerMethodField()
    specs = serializers.JSONField(source='part.specs', read_only=True)
    quantity = serializers.IntegerField(min_value=1, default=1)

    class Meta:
        model = BuildItem
        fields = ['id', 'part_id', 'part_title', 'category', 'unit_price', 'unit_price_uah', 'quantity', 'specs']
        read_only_fields = ['id']

    def get_unit_price_uah(self, obj):
        return _to_uah_str(obj.part.price)


class BuildListSerializer(serializers.ModelSerializer):
    author = serializers.CharField(source='author.username', read_only=True)
    total_price_uah = serializers.SerializerMethodField()

    class Meta:
        model = Build
        fields = ['id', 'title', 'author', 'total_price', 'total_price_uah', 'total_tdp', 'recommended_psu_watts', 'is_public', 'created_at']

    def get_total_price_uah(self, obj):
        return _to_uah_str(obj.total_price)


class BuildCompareSerializer(serializers.ModelSerializer):
    author = serializers.CharField(source='author.username', read_only=True)
    items_count = serializers.IntegerField(source='items.count', read_only=True)
    total_price_uah = serializers.SerializerMethodField()

    class Meta:
        model = Build
        fields = ['id', 'title', 'author', 'total_price', 'total_price_uah', 'total_tdp', 'recommended_psu_watts', 'items_count', 'created_at']

    def get_total_price_uah(self, obj):
        return _to_uah_str(obj.total_price)


class BuildSerializer(serializers.ModelSerializer):
    author = serializers.CharField(source='author.username', read_only=True)
    items = BuildItemSerializer(many=True)
    total_price_uah = serializers.SerializerMethodField()

    class Meta:
        model = Build
        fields = ['id', 'title', 'author', 'total_price', 'total_price_uah', 'total_tdp', 'recommended_psu_watts',
                  'is_public', 'share_token', 'items', 'created_at']
        read_only_fields = ['id', 'author', 'total_price', 'total_tdp', 'recommended_psu_watts', 'share_token', 'created_at', 'updated_at']

    def get_total_price_uah(self, obj):
        return _to_uah_str(obj.total_price)

    def validate(self, attrs):
        if 'items' in attrs:
            validate_build_compatibility(attrs['items'])
        elif self.instance is None:
            raise serializers.ValidationError({"items": ["'items' is required field for build creating"]})
        return attrs

    def create(self, validated_data):
        items_data = validated_data.pop('items')
        total_price, total_tdp, recommended_psu = calc_build_metr(items_data)
        share_token = secrets.token_urlsafe(12)
        with transaction.atomic():
            build = Build.objects.create(
                **validated_data,
                total_price=total_price,
                total_tdp=total_tdp,
                recommended_psu_watts=recommended_psu,
                share_token=share_token
            )
            BuildItem.objects.bulk_create([
                BuildItem(build=build, part=item['part'], quantity=item.get('quantity', 1)) for item in items_data
            ])
        return build

    def update(self, instance, validated_data):
        items_data = validated_data.pop('items', None)
        with transaction.atomic():
            for attr, value in validated_data.items():
                setattr(instance, attr, value)

            if items_data is not None:
                instance.items.all().delete()
                BuildItem.objects.bulk_create([
                    BuildItem(build=instance, part=item['part'], quantity=item.get('quantity', 1)) for item in items_data
                ])
                total_price, total_tdp, recommended_psu = calc_build_metr(items_data)
                instance.total_price = total_price
                instance.total_tdp = total_tdp
                instance.recommended_psu_watts = recommended_psu

            instance.save()
        return instance
