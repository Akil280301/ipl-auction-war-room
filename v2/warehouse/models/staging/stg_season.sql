select * from read_csv_auto('{{ var("data_dir") }}/player_season_stats.csv', header = true)
