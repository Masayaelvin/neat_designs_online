
document.addEventListener("DOMContentLoaded", () => {
    const mainImage = document.getElementById("main-product-image");
    const thumbnails = document.querySelectorAll(".gallery-thumbnail");

    // Handle product image thumbnails.
    thumbnails.forEach((thumbnail) => {
        thumbnail.addEventListener("click", () => {
            if (!mainImage) {
                return;
            }

            mainImage.src = thumbnail.dataset.image;
            mainImage.alt = thumbnail.dataset.alt;

            thumbnails.forEach((item) => {
                item.classList.remove("active");
            });

            thumbnail.classList.add("active");
        });
    });

    const variantDataElement = document.getElementById(
        "product-variant-data"
    );

    const variantInput = document.getElementById("selected-variant-id");
    const quantityInput = document.getElementById("product-quantity");
    const addToCartButton = document.getElementById(
        "add-to-cart-button"
    );

    const priceElement = document.getElementById("product-price");
    const feedbackElement = document.getElementById("variant-feedback");

    // Keep the Add to Bag button disabled until a valid variant is selected.
    function resetCartSelection() {
        if (variantInput) {
            variantInput.value = "";
        }

        if (addToCartButton) {
            addToCartButton.disabled = true;
        }

        if (quantityInput) {
            quantityInput.max = "1";
            quantityInput.value = "1";
        }
    }

    resetCartSelection();

    if (!variantDataElement) {
        return;
    }

    const variants = JSON.parse(variantDataElement.textContent);

    const optionSelects = Array.from(
        document.querySelectorAll(".variant-option")
    );

    function getSelectedOptions() {
        return Object.fromEntries(
            optionSelects.map((select) => [
                select.dataset.option,
                select.value,
            ])
        );
    }

    function updateOptionAvailability() {
        const selected = getSelectedOptions();

        optionSelects.forEach((select) => {
            const currentOption = select.dataset.option;

            const otherSelections = Object.entries(selected).filter(
                ([option, value]) => option !== currentOption && value
            );

            Array.from(select.options).forEach((option) => {
                if (!option.value) {
                    return;
                }

                const available = variants.some((variant) => {
                    const matchesCurrentOption =
                        variant.options[currentOption] === option.value;

                    const matchesOtherSelections =
                        otherSelections.every(
                            ([key, value]) => variant.options[key] === value
                        );

                    return matchesCurrentOption && matchesOtherSelections;
                });

                option.disabled = !available;
            });

            // Clear a selection if it becomes incompatible.
            if (
                select.selectedOptions[0] &&
                select.selectedOptions[0].disabled
            ) {
                select.value = "";
            }
        });
    }

    function updateVariant() {
        updateOptionAvailability();

        const selected = getSelectedOptions();

        const allOptionsSelected = optionSelects.every(
            (select) => selected[select.dataset.option]
        );

        if (optionSelects.length && !allOptionsSelected) {
            resetCartSelection();

            if (feedbackElement) {
                feedbackElement.textContent =
                    "Select your preferred options.";
            }

            return;
        }

        // Products without options use their first available variant.
        const variant = variants.find((item) =>
            Object.entries(selected).every(
                ([key, value]) => item.options[key] === value
            )
        );

        if (!variant) {
            resetCartSelection();

            if (feedbackElement) {
                feedbackElement.textContent =
                    "This combination is not available.";
            }

            return;
        }

        if (priceElement) {
            priceElement.textContent =
                `KSh ${Number(variant.price).toLocaleString("en-KE", {
                    minimumFractionDigits: 2,
                    maximumFractionDigits: 2,
                })}`;
        }

        if (variant.stock < 1) {
            resetCartSelection();

            if (feedbackElement) {
                feedbackElement.textContent =
                    "This option is currently out of stock.";
            }

            return;
        }

        // A valid, in-stock variant can now be added to the bag.
        if (variantInput) {
            variantInput.value = variant.id;
        }
        if (addToCartButton) {
            addToCartButton.disabled = false;
        }

        if (quantityInput) {
            quantityInput.max = String(variant.stock);

            if (Number(quantityInput.value) > variant.stock) {
                quantityInput.value = String(variant.stock);
            }
        }

        if (feedbackElement) {
            feedbackElement.textContent =
                `${variant.stock} available · SKU: ${variant.sku}`;
        }
    }

    optionSelects.forEach((select) => {
        select.addEventListener("change", updateVariant);
    });

    updateVariant();
});
