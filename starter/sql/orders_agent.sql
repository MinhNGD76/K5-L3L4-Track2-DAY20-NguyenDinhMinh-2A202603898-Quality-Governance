CREATE OR REPLACE VIEW serving.orders_agent AS
SELECT o.order_id, c.region, o.status AS order_status, o.amount_vnd,
       -- Che email: ký tự đầu, '***@', tên miền. Giá trị không phải email thì NULL.
       CASE WHEN regexp_full_match(c.email, '[^@\s]+@[^@\s]+')
            THEN left(c.email, 1) || '***@' || split_part(c.email, '@', 2)
       END AS masked_email,
       -- delivery_note đã được thay span PII bằng [EMAIL]/[PHONE]/[NATIONAL_ID] trước khi vào Silver.
       o.delivery_note AS delivery_note
FROM silver.orders o
JOIN customers c USING (customer_id)
