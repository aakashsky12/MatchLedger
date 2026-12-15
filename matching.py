"""Reconcile a pre-joined CSV. Monetary values in the result are integer paise."""
import csv
import io
import re

FIELDS = 'invoice vendor po sku ordered received billed po_price billed_price'.split()


def parse_number(value, money=False):
    pattern = r'[0-9]{1,6}(?:\.[0-9]{1,2})?' if money else r'[0-9]{1,5}'
    if not re.fullmatch(pattern, value):
        raise ValueError('Use whole quantities and INR prices with up to two decimals')
    whole, _, fraction = value.partition('.')
    return int(whole) * 100 + int(fraction.ljust(2, '0')) if money else int(value)


def reconcile(source, price_tolerance_bps=0, quantity_tolerance_bps=0):
    rows = csv.reader(io.StringIO(source.lstrip('\ufeff')), strict=True)
    if next(rows, None) != FIELDS:
        raise ValueError('Header mismatch. Use the sample CSV columns in order.')
    seen, result = set(), []
    for index, row in enumerate(rows, 2):
        if not row:
            continue
        if len(result) >= 500:
            raise ValueError('Limit each batch to 500 lines')
        try:
            if len(row) != len(FIELDS):
                raise ValueError('Expected nine columns')
            labels = [v.strip() for v in row[:4]]
            if any(not v or len(v) > 64 or not v.isprintable() for v in labels):
                raise ValueError('Enter all identifiers using 1–64 printable characters')
            invoice, vendor, po, sku = labels
            key = (po.casefold(), sku.casefold())
            if key in seen:
                raise ValueError('Repeated PO and SKU. Consolidate split lines first.')
            seen.add(key)
            ordered, received, billed, price, rate = [
                parse_number(v.strip(), i >= 3) for i, v in enumerate(row[4:])]
            if not ordered or not billed:
                raise ValueError('Ordered and billed quantities must be positive')
        except ValueError as error:
            raise ValueError(f'Row {index} — {error}') from error

        issues, tolerance_notes = [], []

        def overage_within_tolerance(actual, baseline, tolerance_bps):
            return baseline > 0 and (actual - baseline) * 10000 <= baseline * tolerance_bps

        tolerance_label = f'{quantity_tolerance_bps // 100}.{quantity_tolerance_bps % 100:02}%'
        if billed > ordered:
            if overage_within_tolerance(billed, ordered, quantity_tolerance_bps):
                tolerance_notes.append(f'Quantity above order within {tolerance_label} tolerance')
            else:
                issues.append('Over order')
        if billed > received:
            if overage_within_tolerance(billed, received, quantity_tolerance_bps):
                tolerance_notes.append(f'Quantity above receipt within {tolerance_label} tolerance')
            else:
                issues.append('Short receipt')
        if rate != price:
            difference = abs(rate - price)
            if price > 0 and difference * 10000 <= price * price_tolerance_bps:
                price_label = f'{price_tolerance_bps // 100}.{price_tolerance_bps % 100:02}%'
                tolerance_notes.append(f'Price variance within {price_label} tolerance')
            else:
                issues.append('Price mismatch')
        expected = min(ordered, received, billed) * price
        result.append(dict(invoice=invoice, vendor=vendor, po=po, sku=sku,
                           ordered=ordered, received=received, billed=billed,
                           tolerance_notes=tolerance_notes,
                           price=price, rate=rate, issues=issues, total=billed * rate,
                           expected=expected, variance=billed * rate - expected))
    if not result:
        raise ValueError('Include at least one invoice line')
    return result


def documents(orders, receipts, invoices, price_tolerance_bps=0, quantity_tolerance_bps=0):
    """Join a single batch by PO and SKU, accumulating individual deliveries."""
    def read(source, header, name):
        reader = csv.reader(io.StringIO(source.lstrip('\ufeff')), strict=True)
        if next(reader, None) != header.split():
            raise ValueError(f'{name} header must be {header.replace(" ", ",")}')
        for line, row in enumerate(reader, 2):
            if not row:
                continue
            if len(row) != len(header.split()) or not all(x.strip() for x in row):
                raise ValueError(f'{name} row {line} has missing or extra fields')
            yield [x.strip() for x in row]

    def key(po, sku):
        return po.casefold(), sku.casefold()

    catalog = {}
    for vendor, po, sku, qty, price in read(
            orders, 'vendor po sku ordered po_price', 'Orders'):
        k = key(po, sku)
        if k in catalog:
            raise ValueError(f'Duplicate order line for {po}, {sku}')
        if not parse_number(qty):
            raise ValueError('Order quantity must be positive')
        parse_number(price, True)
        catalog[k] = (vendor, qty, price)

    delivered = {}
    for po, sku, qty in read(receipts, 'po sku received', 'Receipts'):
        k = key(po, sku)
        if k not in catalog:
            raise ValueError(f'Unknown receipt reference {po}, {sku}')
        delivered[k] = delivered.get(k, 0) + parse_number(qty)

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(FIELDS)
    for invoice, vendor, po, sku, billed, rate in read(
            invoices, 'invoice vendor po sku billed billed_price', 'Invoices'):
        k = key(po, sku)
        if k not in catalog:
            raise ValueError(f'Unknown invoice reference {po}, {sku}')
        supplier, ordered, price = catalog[k]
        if supplier.casefold() != vendor.casefold():
            raise ValueError(f'Vendor mismatch for {po}, {sku}')
        writer.writerow([invoice, vendor, po, sku, ordered, delivered.get(k, 0),
                         billed, price, rate])
    return reconcile(output.getvalue(), price_tolerance_bps, quantity_tolerance_bps)
