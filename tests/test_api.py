def test_homepage_and_assets(client):
    home = client.get('/')
    assert home.status_code == 200
    assert b'Convert Your Files' in home.data
    for asset in ('css/style.css', 'js/app.js', 'vendor/pdf.min.mjs', 'vendor/pdf.worker.min.mjs'):
        response = client.get('/assets/' + asset)
        assert response.status_code == 200
        response.close()


def test_health(client):
    response = client.get('/api/health')
    assert response.status_code == 200
    assert response.json['status'] == 'ok'
    assert response.json['limits']['count'] > 0


def test_empty_job_is_rejected(client):
    response = client.post('/api/jobs', json={'files': [], 'format': 'png'})
    assert response.status_code == 400
    assert response.json['error']
