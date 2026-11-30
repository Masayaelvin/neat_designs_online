
import tempfile
import uuid
from io import BytesIO
from pathlib import Path

from PIL import Image as PILImage

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from apps.catalogue.models import Product, ProductImage
from apps.catalogue.services.product import (
    activate_product,
    delete_product,
)
from apps.catalogue.services.product_image import (
    create_product_image,
    delete_product_image,
)


class ProductImageServiceTests(TestCase):
    """Test product image creation, validation and deletion."""

    def setUp(self):
        """Prepare temporary media storage and a test product."""
        self.media_directory = tempfile.TemporaryDirectory()

        self.media_settings = override_settings(
            MEDIA_ROOT=self.media_directory.name
        )
        self.media_settings.enable()

        self.product = Product.objects.create(
            name="Test Product",
            base_price=1500,
        )

    def tearDown(self):
        """Clean up temporary media storage."""
        self.media_settings.disable()
        self.media_directory.cleanup()

    def create_test_image(self):
        """Generate a small valid PNG image for testing."""
        image_buffer = BytesIO()

        image = PILImage.new(
            "RGB",
            (100, 100),
            color="white",
        )
        image.save(image_buffer, format="PNG")
        image_buffer.seek(0)

        return SimpleUploadedFile(
            name=f"{uuid.uuid4().hex}.png",
            content=image_buffer.read(),
            content_type="image/png",
        )

    def create_product_image(self, *, is_primary=False):
        """Create a product image through the service."""
        return create_product_image(
            product=self.product,
            image=self.create_test_image(),
            is_primary=is_primary,
        )

    def test_first_image_becomes_primary_automatically(self):
        """The first image should automatically become primary."""
        image = self.create_product_image()

        self.assertTrue(image.is_primary)

    def test_product_cannot_have_more_than_five_images(self):
        """The service must reject a sixth product image."""
        for _ in range(5):
            self.create_product_image()

        with self.assertRaises(ValidationError):
            self.create_product_image()

        self.assertEqual(
            ProductImage.objects.filter(
                product=self.product
            ).count(),
            5,
        )

    def test_deleting_primary_image_promotes_another_image(self):
        """Deleting the primary image should promote another image."""
        primary_image = self.create_product_image()
        secondary_image = self.create_product_image()

        with self.captureOnCommitCallbacks(execute=True):
            delete_product_image(product_image=primary_image)

        secondary_image.refresh_from_db()

        self.assertTrue(secondary_image.is_primary)
        self.assertFalse(
            ProductImage.objects.filter(
                pk=primary_image.pk
            ).exists()
        )

    def test_active_product_cannot_lose_its_last_image(self):
        """An active product must retain at least one image."""
        self.product.status = Product.Status.ACTIVE
        self.product.save()

        image = self.create_product_image()
        image_path = image.image.path

        with self.assertRaises(ValidationError):
            delete_product_image(product_image=image)

        self.assertTrue(
            ProductImage.objects.filter(pk=image.pk).exists()
        )
        self.assertTrue(Path(image_path).exists())

    def test_draft_product_can_lose_its_last_image(self):
        """Draft products are allowed to have no images."""
        image = self.create_product_image()
        image_path = image.image.path

        with self.captureOnCommitCallbacks(execute=True):
            delete_product_image(product_image=image)

        self.assertFalse(
            ProductImage.objects.filter(pk=image.pk).exists()
        )
        self.assertFalse(Path(image_path).exists())

    def test_image_file_is_deleted_after_successful_deletion(self):
        """The physical file should be removed after commit."""
        image = self.create_product_image()
        image_path = image.image.path

        with self.captureOnCommitCallbacks(execute=True):
            delete_product_image(product_image=image)

        self.assertFalse(Path(image_path).exists())

    def test_deleting_product_removes_its_database_records(self):
        """Deleting a product also deletes its related image records."""
        self.create_product_image()
        self.create_product_image()

        product_id = self.product.pk

        with self.captureOnCommitCallbacks(execute=True):
            delete_product(product=self.product)

        self.assertFalse(
            Product.objects.filter(pk=product_id).exists()
        )
        self.assertFalse(
            ProductImage.objects.filter(
                product_id=product_id
            ).exists()
        )

    def test_deleting_product_removes_physical_image_files(self):
        """Product deletion removes image files after commit."""
        first_image = self.create_product_image()
        second_image = self.create_product_image()

        image_paths = [
            Path(first_image.image.path),
            Path(second_image.image.path),
        ]

        with self.captureOnCommitCallbacks(execute=True):
            delete_product(product=self.product)

        for image_path in image_paths:
            self.assertFalse(image_path.exists())
