-- every past auction row (explicit types so an empty file still works)
select * from read_csv('{{ var("data_dir") }}/auction_history.csv', header = true,
       columns = {'season': 'INTEGER', 'player': 'VARCHAR', 'team': 'VARCHAR', 'price_cr': 'DOUBLE', 'base_cr': 'DOUBLE', 'role': 'VARCHAR', 'country': 'VARCHAR', 'sold': 'BOOLEAN'})
