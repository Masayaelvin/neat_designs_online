
import tempfile
import uuid
from io import BytesIO
from pathlib import Path

from PIL import Image as PILImage

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from apps.catalogue.models import Product, ProductImage
from apps.catalogue.services.product_service import (
    activate_product,
    delete_product,
)
from apps.catalogue.services.product_image_service import (
    create_product_image,
    delete_product_image,
)

from apps.catalogue.services.product_image_service import (
    create_product_image,
    delete_product_image,
    update_product_image,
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

    def test_upload_generates_webp_derivatives(self):
        """Uploads should generate display and thumbnail WebP files."""
        image = create_product_image(
            product=self.product,
            image=self.create_test_image(),
        )

        self.assertTrue(Path(image.display_image.path).exists())
        self.assertTrue(Path(image.thumbnail_image.path).exists())

        with PILImage.open(image.display_image.path) as display:
            self.assertEqual(display.format, "WEBP")

        with PILImage.open(image.thumbnail_image.path) as thumbnail:
            self.assertEqual(thumbnail.format, "WEBP")

    def test_upload_rejects_files_larger_than_two_mb(self):
        """Uploads exceeding the configured size limit are rejected."""
        oversized_file = SimpleUploadedFile(
            name="oversized.png",
            content=b"x" * (2 * 1024 * 1024 + 1),
            content_type="image/png",
        )

        with self.assertRaises(ValidationError):
            create_product_image(
                product=self.product,
                image=oversized_file,
            )

    def test_replacing_image_generates_new_derivatives(self):
        """Replacing an image should generate fresh WebP derivatives."""
        original = self.create_product_image()

        old_paths = [
            Path(original.image.path),
            Path(original.display_image.path),
            Path(original.thumbnail_image.path),
        ]

        replacement = self.create_test_image()

        with self.captureOnCommitCallbacks(execute=True):
            updated = update_product_image(
                product_image=original,
                image=replacement,
                variant=None,
                alt_text="Replacement image",
                is_primary=True,
                display_order=1,
            )

        updated.refresh_from_db()

        new_paths = [
            Path(updated.image.path),
            Path(updated.display_image.path),
            Path(updated.thumbnail_image.path),
        ]

        for path in new_paths:
            self.assertTrue(path.exists())

        for path in old_paths:
            self.assertFalse(path.exists())

        with PILImage.open(updated.display_image.path) as display:
            self.assertEqual(display.format, "WEBP")

        with PILImage.open(updated.thumbnail_image.path) as thumbnail:
            self.assertEqual(thumbnail.format, "WEBP")

        self.assertEqual(
            updated.alt_text,
            "Replacement image",
        )

    def test_metadata_update_preserves_existing_image_files(self):
        """Metadata changes should not regenerate or delete image files."""
        image = self.create_product_image()

        original_paths = [
            image.image.name,
            image.display_image.name,
            image.thumbnail_image.name,
        ]

        updated = update_product_image(
            product_image=image,
            image=None,
            variant=None,
            alt_text="Updated description",
            is_primary=True,
            display_order=2,
        )

        updated.refresh_from_db()

        updated_paths = [
            updated.image.name,
            updated.display_image.name,
            updated.thumbnail_image.name,
        ]

        self.assertEqual(updated_paths, original_paths)
        self.assertEqual(
            updated.alt_text,
            "Updated description",
        )

        for file_path in (
            updated.image.path,
            updated.display_image.path,
            updated.thumbnail_image.path,
        ):
            self.assertTrue(Path(file_path).exists())

    def test_failed_replacement_preserves_existing_image(self):
        """An invalid replacement must not damage the existing image."""
        image = self.create_product_image()

        original_paths = [
            image.image.path,
            image.display_image.path,
            image.thumbnail_image.path,
        ]

        oversized_file = SimpleUploadedFile(
            name="oversized.png",
            content=b"x" * (2 * 1024 * 1024 + 1),
            content_type="image/png",
        )

        with self.assertRaises(ValidationError):
            update_product_image(
                product_image=image,
                image=oversized_file,
                variant=None,
                alt_text=image.alt_text,
                is_primary=image.is_primary,
                display_order=image.display_order,
            )

        image.refresh_from_db()

        current_paths = [
            image.image.path,
            image.display_image.path,
            image.thumbnail_image.path,
        ]

        self.assertEqual(current_paths, original_paths)

        for file_path in original_paths:
            self.assertTrue(Path(file_path).exists())

    def test_replacement_can_change_primary_image(self):
        """Promoting a replacement image clears the previous primary."""
        primary_image = self.create_product_image(
            is_primary=True,
        )
        secondary_image = self.create_product_image()

        updated = update_product_image(
            product_image=secondary_image,
            image=self.create_test_image(),
            variant=None,
            alt_text="New primary image",
            is_primary=True,
            display_order=0,
        )

        primary_image.refresh_from_db()
        updated.refresh_from_db()

        self.assertFalse(primary_image.is_primary)
        self.assertTrue(updated.is_primary)

        self.assertEqual(
            ProductImage.objects.filter(
                product=self.product,
                is_primary=True,
            ).count(),
            1,
        )