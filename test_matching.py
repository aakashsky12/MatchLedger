import unittest
from matching import FIELDS, reconcile


class MatchTests(unittest.TestCase):
    def check_line(self, values):
        return reconcile(','.join(FIELDS) + '\nI,V,P,S,' + values)[0]

    def test_partial_delivery(self):
        self.assertEqual(self.check_line('10,6,4,1.10,1.1')['issues'], [])

    def test_missing_receipt(self):
        self.assertEqual(self.check_line('10,0,4,1,1')['variance'], 400)

    def test_combined(self):
        row = self.check_line('10,8,12,1,1.25')
        self.assertEqual(len(row['issues']), 3)
        self.assertEqual(row['variance'], 700)

    def test_discount(self):
        self.assertEqual(self.check_line('1,1,1,1,0.99')['variance'], -1)

    def test_duplicate(self):
        with self.assertRaisesRegex(ValueError, 'Repeated'):
            self.check_line('2,2,1,1,1\nB,V,p,s,2,2,1,1,1')

    def test_invalid(self):
        for value in ['-1,1,1,1,1', '1,1,1,0.001,1', '1,1,0,1,1']:
            with self.assertRaises(ValueError):
                self.check_line(value)


class ReceiptTests(unittest.TestCase):
    def test_split_and_missing(self):
        from matching import documents
        rows = documents('vendor,po,sku,ordered,po_price\nV,P,A,5,10\nV,P,B,5,10',
                         'po,sku,received\np,a,3\nP,A,2',
                         'invoice,vendor,po,sku,billed,billed_price\nI,V,P,A,5,10\nI,V,P,B,5,10')
        self.assertEqual(rows[0]['issues'], [])
        self.assertEqual(rows[1]['issues'], ['Short receipt'])
