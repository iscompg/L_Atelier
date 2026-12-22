
def test_seed_and_analytics(db_engine, owner_client):
    with owner_client() as client:
        assert client.get('/health').json()['status']=='ok'
        assert len(client.get('/menu').json())==4
        result=client.get('/analytics/summary').json()
        assert result['total_orders']==4
        assert result['completed_order_revenue_paise']==104000
        assert result['available_staff']==4
        assert {a['ingredient'] for a in client.get('/inventory/alerts').json()}=={'Paneer','Chicken'}
    with owner_client() as client:
        assert client.get('/analytics/summary').json()['total_orders']==4

def test_order_lifecycle(db_engine, owner_client):
    with owner_client() as client:
        r=client.post('/orders',json={'items':[{'menu_id':1,'quantity':2}]})
        assert r.status_code==201 and r.json()['total_paise']==48000
        oid=r.json()['order_id']
        listed=next(o for o in client.get('/orders').json() if o['id']==oid)
        assert listed['items']==[{'menu_id':1,'name':'Paneer Tikka','quantity':2}] and listed['total_paise']==48000
        url=f'/orders/{oid}/status'
        assert client.patch(url,json={'status':'completed'}).status_code==409
        assert client.patch(url,json={'status':'preparing'}).status_code==200
        assert client.patch(url,json={'status':'completed'}).status_code==200
        assert client.get('/analytics/summary').json()['completed_order_revenue_paise']==152000
        assert client.patch(url,json={'status':'cancelled'}).status_code==409

def test_invalid_order(db_engine, owner_client):
    with owner_client() as client:
        assert client.post('/orders',json={'items':[{'menu_id':999,'quantity':1}]}).status_code==404
        assert client.post('/orders',json={'items':[{'menu_id':1,'quantity':0}]}).status_code==422
        assert client.post('/orders',json={'items':[]}).status_code==422
        assert client.get('/analytics/summary').json()['total_orders']==4


def test_project_name_in_api_documentation(db_engine):
    from app.main import create_app
    assert create_app(db_engine).openapi()["info"]["title"] == "L'Atelier"
