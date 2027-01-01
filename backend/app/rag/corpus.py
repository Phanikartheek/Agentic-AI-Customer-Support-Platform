"""Synthetic ShopEase knowledge base corpus aligned with approved business rules."""

SHOPEASE_KNOWLEDGE_DOCUMENTS: tuple[dict[str, str], ...] = (
    {
        "title": "ShopEase Return Policy",
        "doc_type": "return_policy",
        "source_filename": "return_policy.md",
        "content": (
            "ShopEase Return Policy Overview. "
            "Our default return window is 14 calendar days from the actual delivery date. "
            "Category-specific return rules override the default window: "
            "Electronics items have a 7-day return window from delivery. "
            "Books have a 7-day return window from delivery. "
            "Clothing items have a 14-day return window from delivery with original tags attached. "
            "Footwear items have a 14-day return window from delivery in unworn condition. "
            "Digital products, software licenses, and e-books are strictly non-returnable. "
            "If any product arrives damaged, defective, or physically broken, it must be escalated "
            "for human support agent review and is never auto-approved or auto-rejected."
        ),
    },
    {
        "title": "ShopEase Refund and Settlement Policy",
        "doc_type": "refund_policy",
        "source_filename": "refund_policy.md",
        "content": (
            "ShopEase Refund Policy and Settlement Timelines. "
            "Once a refund is approved by an authorized support agent or billing team, "
            "refund settlement takes 5 to 7 business days (excluding Saturdays and Sundays) "
            "to reflect in the customer's original payment method. "
            "Refund statuses include requested, approved, processing, completed, and rejected. "
            "AI assistants can check refund status and estimated settlement dates, "
            "but AI assistants cannot independently approve or authorize refunds."
        ),
    },
    {
        "title": "ShopEase Shipping and Delivery Information",
        "doc_type": "shipping_info",
        "source_filename": "shipping_info.md",
        "content": (
            "ShopEase Shipping and Delivery Timelines. "
            "Standard domestic delivery across India takes 3 to 5 business days after dispatch. "
            "Express shipping takes 1 to 2 business days in metro cities. "
            "Customers can track shipped orders using their order number "
            "(for example ORD-DEMO-001) after signing in to their ShopEase account. "
            "If a shipment is delayed beyond the estimated delivery date, customers can open a "
            "support ticket or ask our assistant to escalate to a human delivery specialist."
        ),
    },
    {
        "title": "ShopEase Order Cancellation Policy",
        "doc_type": "cancellation_policy",
        "source_filename": "cancellation_policy.md",
        "content": (
            "ShopEase Order Cancellation Rules. "
            "Orders in processing status can be requested for cancellation before carrier pickup. "
            "Once an order moves to shipped status, cancellation is no longer possible and the "
            "customer should follow the standard return policy after delivery. "
            "Cancelled prepaid orders are refunded within 5 to 7 business days."
        ),
    },
    {
        "title": "ShopEase Product Care and Warranty FAQ",
        "doc_type": "product_info",
        "source_filename": "product_info.md",
        "content": (
            "ShopEase Product Specifications and Warranty Information. "
            "Electronics such as laptops, headphones, and smartwatches include manufacturer "
            "warranty details on the product specification sheet. "
            "For hardware defects discovered after the 7-day electronics return window, "
            "customers should contact the manufacturer service center or request human support. "
            "Clothing and footwear sizing charts are available on each product page."
        ),
    },
    {
        "title": "ShopEase Customer Support Escalation Procedures",
        "doc_type": "support_procedure",
        "source_filename": "support_procedures.md",
        "content": (
            "ShopEase Human Escalation Procedures. "
            "Customers may request a human support agent at any time. "
            "Damaged product reports, unresolved complaints, explicit refund approval requests, "
            "and queries where policy knowledge is insufficient are automatically escalated by "
            "creating a support ticket with a summarized conversation history. "
            "Support agents review escalated tickets, reply to customers, and resolve tickets."
        ),
    },
    {
        "title": "ShopEase Gift Wrapping Policy",
        "doc_type": "policy",
        "source_filename": "gift_wrapping_policy.md",
        "content": (
            "ShopEase Gift Wrapping Policy. "
            "Gift wrapping is available for eligible physical items at ₹49 per eligible "
            "physical item. "
            "Customers may include a personalized gift message with a maximum length of "
            "150 characters. "
            "Digital products, software licenses, and e-books are not eligible for gift wrapping."
        ),
    },
)
