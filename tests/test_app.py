import io
import os
import unittest
from pathlib import Path
from PIL import Image
os.environ['DATABASE_URL'] = 'sqlite:///:memory:'
os.environ['SECRET_KEY'] = 'local-test-secret-only'
os.environ['STARBUCKS_ADMIN_PASSWORD'] = 'local-test-admin-only'
os.environ.pop('STARBUCKS_INIT_DB',None)
from app import app, db, Product, Order, User, ProductImage, init_db

class StoreTests(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True)
        with app.app_context():
            db.drop_all();db.create_all()
            db.session.add(Product(name='Test product',category='coffee',price=10000,discount=15,image='item1.png',is_special=True));db.session.commit()
        self.client=app.test_client()
    def register(self,email='test@example.invalid'):
        return self.client.post('/api/signup',json={'name':'Test customer','email':email,'password':'a strong test password','confirm_password':'a strong test password'})
    def login(self,email='test@example.invalid'):
        return self.client.post('/api/login',json={'email':email,'password':'a strong test password'})
    def admin(self):
        return self.client.post('/api/admin/login',json={'password':'local-test-admin-only'})
    def test_guest_auth_and_validation(self):
        self.assertEqual(self.client.get('/api/session').json,{'authenticated':False})
        self.assertEqual(self.client.get('/images/item4.png').mimetype,'image/webp')
        self.assertEqual(self.client.get('/static/images/item4.png').mimetype,'image/webp')
        self.assertEqual(self.client.get('/api/user').status_code,401)
        self.assertTrue(self.client.get('/api/user').is_json)
        self.assertEqual(self.client.get('/account').status_code,302)
        self.assertEqual(self.client.post('/api/signup',json={'name':[],'email':1,'password':{}}).status_code,400)
        self.assertEqual(self.client.post('/api/signup',json=[]).status_code,400)
        self.assertEqual(self.client.post('/api/signup',json={'name':'A','email':'bad','password':'abcdef','confirm_password':'abcdef'}).status_code,400)
        self.assertEqual(self.client.post('/api/login',json={},headers={'Origin':'https://evil.example'}).status_code,403)
        self.assertEqual(self.client.get('/api/product/999').status_code,404)
        self.assertTrue(self.client.get('/api/product/999').is_json)
    def test_checkout_and_account(self):
        self.assertEqual(self.register().status_code,200);self.assertEqual(self.register('TEST@example.invalid').status_code,400)
        self.assertEqual(self.login().status_code,200);self.assertEqual(self.client.get('/login').status_code,302)
        self.assertEqual(self.client.get('/api/user').status_code,200)
        self.assertEqual(self.client.post('/api/add_to_cart',json={'product_id':1}).status_code,200)
        orders=self.client.get('/api/orders').json;self.assertEqual(orders[0]['price'],'8500')
        with app.app_context():
            db.session.get(Order,orders[0]['id']).status='ارسال شده';db.session.commit()
        self.client.post('/api/add_to_cart',json={'product_id':1});self.client.post('/api/clear_cart')
        self.assertEqual(len(self.client.get('/api/orders').json),1)
        self.assertEqual(self.client.get('/api/logout').status_code,405);self.assertEqual(self.client.post('/api/logout').status_code,200)
        self.assertEqual(self.client.get('/api/user').status_code,401)
    def test_reviews_tickets_contact(self):
        self.register();self.login()
        self.assertEqual(self.client.post('/api/add_review/1',json={'content':'x','rating':8}).status_code,400)
        self.assertEqual(self.client.post('/api/add_review/1',json={'content':'test','rating':4}).status_code,200)
        review=self.client.get('/api/product/1').json['reviews'][0];self.assertEqual(review['rating'],4)
        self.assertEqual(self.client.post(f"/api/delete_review/{review['id']}").status_code,200)
        self.assertEqual(self.client.post('/api/ticket',json={'subject':'test','message':'message','priority':'bad'}).status_code,400)
        t=self.client.post('/api/ticket',json={'subject':'test','message':'message','priority':'normal'}).json
        self.assertTrue(t['success']);self.assertEqual(self.client.post('/api/ticket/reply/'+t['ticket_id'],json={'reply_text':'reply'}).status_code,200)
        self.assertEqual(len(self.client.get('/api/tickets').json),1)
        self.assertEqual(self.client.post('/api/contact',json={'name':'Test','email':'bad','message':'hello'}).status_code,400)
        self.assertEqual(self.client.post('/api/contact',json={'name':'Test','email':'test@example.invalid','message':'hello'}).status_code,200)
    def test_admin_product_media(self):
        fields={'name':'Uploaded','category':'coffee','price':'7500','discount':'20','is_special':'true','specs':'{"type":"test"}'}
        self.assertEqual(self.client.get('/api/admin/orders').status_code,403)
        self.assertEqual(self.admin().status_code,200)
        self.assertEqual(self.client.post('/api/admin/products',data={**fields,'discount':'101'}).status_code,400)
        self.assertEqual(self.client.post('/api/admin/products',data={**fields,'image':(io.BytesIO(b'invalid'),'bad.png')}).status_code,400)
        img=io.BytesIO();Image.new('RGB',(16,16),'green').save(img,'PNG');img.seek(0)
        r=self.client.post('/api/admin/products',data={**fields,'image':(img,'sample.png')});self.assertEqual(r.status_code,200);created=r.json['product'];self.assertTrue(created['is_special'])
        asset=self.client.get('/images/'+created['image']);self.assertEqual(asset.status_code,200);self.assertEqual(asset.mimetype,'image/webp')
        self.assertEqual(self.client.put('/api/admin/products/'+str(created['id']),data={'price':'8000'}).json['product']['is_special'],True)
        self.assertEqual(self.client.delete('/api/admin/products/'+str(created['id'])).status_code,200)
        self.assertEqual(self.client.get('/images/'+created['image']).status_code,404)
        self.assertEqual(self.client.delete('/api/admin/products/1').status_code,200); self.assertTrue(Path('static/images/item1.png').exists())

if __name__=='__main__':unittest.main()
