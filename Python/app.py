from flask import Flask, render_template, request, redirect, url_for

app = Flask(__name__)

@app.route("/")
def home():
    return render_template("home.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        # Temporary behavior until authentication is added
        return redirect(url_for("profile"))

    return render_template("login.html")

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        # Temporary behavior until the backend saves the user
        return redirect(url_for("login"))

    return render_template("register.html")

@app.route("/profile")
def profile():
    return render_template("profile.html")

@app.route("/search")
def search():
    return render_template("search.html")

@app.route("/request-session", methods=["GET", "POST"])
def request_session():
    if request.method == "POST":
        return render_template("request_confirmation.html")

    return render_template("request_session.html")

if __name__ == "__main__":
    app.run(debug=True)

