from flask import Flask

app = Flask(__name__)

@app.get("/")
def inicio():
    return "Call2Help está funcionando!"