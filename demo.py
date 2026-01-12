import mysql.connector as sql

mydb = sql.connect(host = 'localhost', user='root',passwd='rayden25')

mkycursor = mydb.cursor()
mkycursor.execute('SELECT odbus_sources \
                   from movies.odbus_sources\
                   order by odbus_sources desc')
result = mkycursor.fetchall()


for i in result: print(i)