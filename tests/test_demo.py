from src.demo import generate,build,crawl,query,access_check

def test_end_to_end():
    generate();gold,counts=build();catalog=crawl();result=query()
    assert counts['bronze_records']==90
    assert counts['balanced']
    assert len(gold)==3 and len(result)==3
    assert gold.occupancy_rate_pct.between(0,100).all()
    assert gold.cancellation_rate_pct.between(0,100).all()
    assert 'gold' in catalog['tables']
    assert access_check('data_engineer','run_pipeline')
    assert not access_check('analyst','run_pipeline')
