select *, lower(trim(name)) as name_key from read_csv_auto('{{ var("auction_dir") }}/pool.csv', header = true)
