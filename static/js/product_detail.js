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

    if (!variantDataElement) {
        return;
    }

    const variants = JSON.parse(variantDataElement.textContent);
    const optionSelects = Array.from(
        document.querySelectorAll(".variant-option")
    );

    const priceElement = document.getElementById("product-price");
    const feedbackElement = document.getElementById("variant-feedback");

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

                    return (
                        matchesCurrentOption &&
                        matchesOtherSelections
                    );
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
            feedbackElement.textContent =
                "Select your preferred options.";
            return;
        }

        const variant = variants.find((item) =>
            Object.entries(selected).every(
                ([key, value]) => item.options[key] === value
            )
        );

        if (!variant) {
            feedbackElement.textContent =
                "This combination is not available.";
            return;
        }

        priceElement.textContent =
            `KSh ${Number(variant.price).toLocaleString("en-KE", {
                minimumFractionDigits: 2,
                maximumFractionDigits: 2,
            })}`;

        if (variant.stock > 0) {
            feedbackElement.textContent =
                `${variant.stock} available · SKU: ${variant.sku}`;
        } else {
            feedbackElement.textContent =
                "This option is currently out of stock.";
        }
    }

    optionSelects.forEach((select) => {
        select.addEventListener("change", updateVariant);
    });

    // Products without options can still have a single variant.
    if (optionSelects.length === 0 && variants.length > 0) {
        const variant = variants[0];

        priceElement.textContent =
            `KSh ${Number(variant.price).toLocaleString("en-KE", {
                minimumFractionDigits: 2,
                maximumFractionDigits: 2,
            })}`;

        feedbackElement.textContent = variant.stock > 0
            ? `${variant.stock} available · SKU: ${variant.sku}`
            : "This product is currently out of stock.";
    }

    updateOptionAvailability();
});