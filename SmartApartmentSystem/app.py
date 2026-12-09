import os, re
from datetime import datetime
from functools import wraps
from statistics import mean
from flask import Flask, render_template, redirect, url_for, flash, request, abort
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from dotenv import load_dotenv
from config import Config
from models import db, User, Apartment, Review, Visit, MaintenanceRequest, favorites

load_dotenv()
app = Flask(__name__)
app.config.from_object(Config)
os.makedirs(os.path.join(app.root_path, "instance"), exist_ok=True)
os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
db.init_app(app)
login_manager = LoginManager(app)
login_manager.login_view = "login"
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))

def role_required(*roles):
    def decorator(fn):
        @wraps(fn)
        @login_required
        def wrapped(*args, **kwargs):
            if current_user.role not in roles:
                abort(403)
            return fn(*args, **kwargs)
        return wrapped
    return decorator

def compatibility_score(apartment, prefs):
    # Transparent rule-based score; not an AI-verified assessment.
    weights = {"budget": 35, "commute": 25, "bedrooms": 15, "facilities": 15, "noise": 10}
    score = 0
    budget = int(prefs.get("budget") or 0)
    if budget:
        score += weights["budget"] * min(1, budget / max(apartment.rent, 1)) if apartment.rent <= budget else weights["budget"] * max(0, 1 - (apartment.rent-budget)/budget)
    else: score += weights["budget"] * .5
    commute = int(prefs.get("commute") or 0)
    score += weights["commute"] * (1 if not commute else max(0, min(1, (commute + 10 - apartment.commute_minutes)/(commute + 10))))
    beds = int(prefs.get("bedrooms") or 0)
    score += weights["bedrooms"] * (1 if not beds or apartment.bedrooms >= beds else .3)
    wanted = {x.strip().lower() for x in prefs.get("facilities", "").split(",") if x.strip()}
    actual = {x.strip().lower() for x in apartment.facilities.split(",") if x.strip()}
    score += weights["facilities"] * (len(wanted & actual)/len(wanted) if wanted else .5)
    noise = prefs.get("noise", "")
    score += weights["noise"] * (1 if not noise or apartment.noise_level.lower() == noise.lower() else .3)
    return round(max(0, min(100, score)))

def seed_data():
    if User.query.filter_by(email="admin@smartapartment.local").first(): return
    from werkzeug.security import generate_password_hash
    admin = User(name="Administrator", email="admin@smartapartment.local", password_hash=generate_password_hash("Admin@12345"), role="admin")
    owner = User(name="Demo Owner", email="owner@example.com", password_hash=generate_password_hash("Owner@12345"), role="owner")
    tenant = User(name="Demo Tenant", email="tenant@example.com", password_hash=generate_password_hash("Tenant@12345"), role="tenant")
    db.session.add_all([admin, owner, tenant]); db.session.flush()
    db.session.add_all([
        Apartment(owner_id=owner.id, title="Sunny 2BHK near campus", city="Mysuru", address="Vijayanagar, Mysuru", rent=11000, deposit=50000, bedrooms=2, bathrooms=2, facilities="Wi-Fi,Parking,Water supply", description="Bright apartment with nearby shops. Verify details during your visit.", commute_minutes=15, noise_level="Low", maintenance=800),
        Apartment(owner_id=owner.id, title="Compact 1BHK in city", city="Mysuru", address="Kuvempunagar, Mysuru", rent=8000, deposit=30000, bedrooms=1, bathrooms=1, facilities="Water supply,Parking", description="Compact apartment close to local facilities.", commute_minutes=25, noise_level="Medium", maintenance=500)
    ])
    db.session.commit()

@app.route("/")
def index():
    apartments = Apartment.query.filter_by(available=True).order_by(Apartment.created_at.desc()).limit(6).all()
    return render_template("index.html", apartments=apartments)

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name, email, password = request.form.get("name","").strip(), request.form.get("email","").strip().lower(), request.form.get("password","")
        role = request.form.get("role", "tenant")
        if role not in ("tenant", "owner"): flash("Choose a valid account type.", "danger")
        elif not name or not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email): flash("Enter a name and valid email.", "danger")
        elif len(password) < 8: flash("Password must contain at least 8 characters.", "danger")
        elif User.query.filter_by(email=email).first(): flash("An account with that email already exists.", "danger")
        else:
            user = User(name=name, email=email, password_hash=generate_password_hash(password), role=role)
            db.session.add(user); db.session.commit()
            login_user(user); flash("Account created successfully.", "success")
            return redirect(url_for("dashboard"))
    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user = User.query.filter_by(email=request.form.get("email","").strip().lower()).first()
        if user and check_password_hash(user.password_hash, request.form.get("password","")):
            login_user(user); return redirect(url_for("dashboard"))
        flash("Invalid email or password.", "danger")
    return render_template("login.html")

@app.route("/logout")
@login_required
def logout():
    logout_user(); flash("You have been logged out.", "info"); return redirect(url_for("index"))

@app.route("/dashboard")
@login_required
def dashboard():
    if current_user.role == "owner":
        apartments = Apartment.query.filter_by(owner_id=current_user.id).all()
        visits = Visit.query.join(Apartment).filter(Apartment.owner_id == current_user.id).order_by(Visit.created_at.desc()).all()
        return render_template("owner_dashboard.html", apartments=apartments, visits=visits)
    if current_user.role == "admin":
        return render_template("admin_dashboard.html", users=User.query.count(), apartments=Apartment.query.count(), reports=0)
    saved = current_user.saved_apartments
    return render_template("tenant_dashboard.html", saved=saved)

@app.route("/apartments")
def apartments():
    query = Apartment.query.filter_by(available=True)
    city = request.args.get("city","").strip()
    max_rent = request.args.get("max_rent","").strip()
    beds = request.args.get("bedrooms","").strip()
    if city: query = query.filter(Apartment.city.ilike(f"%{city}%"))
    if max_rent.isdigit(): query = query.filter(Apartment.rent <= int(max_rent))
    if beds.isdigit(): query = query.filter(Apartment.bedrooms >= int(beds))
    items = query.order_by(Apartment.created_at.desc()).all()
    prefs = {"budget": max_rent, "bedrooms": beds, "commute": request.args.get("commute",""), "facilities": request.args.get("facilities",""), "noise": request.args.get("noise","")}
    scored = [(a, compatibility_score(a, prefs)) for a in items]
    scored.sort(key=lambda x: x[1], reverse=True)
    return render_template("apartments.html", scored=scored)

@app.route("/apartment/<int:apartment_id>")
def apartment_detail(apartment_id):
    apartment = db.get_or_404(Apartment, apartment_id)
    reviews = Review.query.filter_by(apartment_id=apartment.id).order_by(Review.created_at.desc()).all()
    avg_rating = round(mean([r.rating for r in reviews]), 1) if reviews else None
    return render_template("apartment_detail.html", apartment=apartment, reviews=reviews, avg_rating=avg_rating)

@app.route("/owner/apartment/new", methods=["GET", "POST"])
@role_required("owner")
def apartment_new():
    if request.method == "POST":
        try:
            rent, deposit = int(request.form["rent"]), int(request.form.get("deposit") or 0)
            beds, baths = int(request.form.get("bedrooms") or 1), int(request.form.get("bathrooms") or 1)
            commute, maintenance = int(request.form.get("commute_minutes") or 30), int(request.form.get("maintenance") or 0)
            if rent < 0 or min(deposit,beds,baths,commute,maintenance) < 0: raise ValueError()
        except (ValueError, KeyError):
            flash("Enter valid non-negative numbers.", "danger"); return render_template("apartment_form.html")
        image_name = None
        upload = request.files.get("photo")
        if upload and upload.filename:
            filename = secure_filename(upload.filename)
            ext = filename.rsplit(".",1)[-1].lower() if "." in filename else ""
            if ext not in ALLOWED_EXTENSIONS: flash("Only PNG, JPG and WEBP images are allowed.", "danger"); return render_template("apartment_form.html")
            image_name = f"{current_user.id}_{int(datetime.utcnow().timestamp())}_{filename}"
            upload.save(os.path.join(app.config["UPLOAD_FOLDER"], image_name))
        a = Apartment(owner_id=current_user.id, title=request.form["title"].strip(), city=request.form["city"].strip(), address=request.form["address"].strip(), rent=rent, deposit=deposit, bedrooms=beds, bathrooms=baths, facilities=request.form.get("facilities",""), description=request.form.get("description",""), commute_minutes=commute, noise_level=request.form.get("noise_level","Unknown"), maintenance=maintenance, image_filename=image_name)
        if not a.title or not a.city or not a.address: flash("Title, city and address are required.", "danger")
        else:
            db.session.add(a); db.session.commit(); flash("Apartment listing created.", "success"); return redirect(url_for("dashboard"))
    return render_template("apartment_form.html")

@app.route("/owner/apartment/<int:apartment_id>/delete", methods=["POST"])
@role_required("owner")
def apartment_delete(apartment_id):
    a = db.get_or_404(Apartment, apartment_id)
    if a.owner_id != current_user.id: abort(403)
    db.session.delete(a); db.session.commit(); flash("Listing deleted.", "info"); return redirect(url_for("dashboard"))

@app.route("/favorite/<int:apartment_id>", methods=["POST"])
@role_required("tenant")
def favorite(apartment_id):
    a = db.get_or_404(Apartment, apartment_id)
    if a in current_user.saved_apartments: current_user.saved_apartments.remove(a)
    else: current_user.saved_apartments.append(a)
    db.session.commit(); return redirect(request.referrer or url_for("apartments"))

@app.route("/favorites")
@role_required("tenant")
def favorites_page():
    return render_template("favorites.html", apartments=current_user.saved_apartments)

@app.route("/compare")
def compare():
    ids = request.args.getlist("id")
    items = Apartment.query.filter(Apartment.id.in_(ids)).all() if ids else []
    return render_template("compare.html", apartments=items)

@app.route("/review/<int:apartment_id>", methods=["POST"])
@role_required("tenant")
def review(apartment_id):
    a = db.get_or_404(Apartment, apartment_id)
    rating = int(request.form.get("rating", 0))
    if rating not in range(1,6): flash("Rating must be from 1 to 5.", "danger")
    elif Review.query.filter_by(apartment_id=a.id, user_id=current_user.id).first(): flash("You have already reviewed this listing.", "warning")
    else:
        db.session.add(Review(apartment_id=a.id, user_id=current_user.id, rating=rating, comment=request.form.get("comment","")[:1000])); db.session.commit(); flash("Review submitted.", "success")
    return redirect(url_for("apartment_detail", apartment_id=a.id))

@app.route("/visit/<int:apartment_id>", methods=["POST"])
@role_required("tenant")
def visit(apartment_id):
    a = db.get_or_404(Apartment, apartment_id)
    date = request.form.get("date","")
    if not date: flash("Choose a preferred visit date.", "danger")
    else:
        db.session.add(Visit(apartment_id=a.id, tenant_id=current_user.id, requested_date=date)); db.session.commit(); flash("Visit request sent to the owner.", "success")
    return redirect(url_for("apartment_detail", apartment_id=a.id))

@app.route("/visit/<int:visit_id>/status", methods=["POST"])
@role_required("owner")
def visit_status(visit_id):
    v = db.get_or_404(Visit, visit_id)
    if v.apartment.owner_id != current_user.id: abort(403)
    status = request.form.get("status")
    if status in ("Accepted","Rejected","Rescheduled"): v.status=status; db.session.commit()
    return redirect(url_for("dashboard"))

@app.route("/maintenance/<int:apartment_id>", methods=["POST"])
@role_required("tenant")
def maintenance(apartment_id):
    a = db.get_or_404(Apartment, apartment_id)
    desc = request.form.get("description","").strip()
    if desc: db.session.add(MaintenanceRequest(apartment_id=a.id, tenant_id=current_user.id, description=desc[:1500])); db.session.commit(); flash("Maintenance request submitted.", "success")
    return redirect(url_for("apartment_detail", apartment_id=a.id))

@app.route("/chatbot", methods=["GET","POST"])
def chatbot():
    answer = None
    if request.method == "POST":
        question = request.form.get("question","").lower()
        if any(w in question for w in ["budget","rent","cost","expense"]):
            answer = "Check both monthly rent and one-time costs such as deposit and brokerage. Use the apartment comparison and monthly cost estimate before deciding."
        elif any(w in question for w in ["visit","owner","contact"]):
            answer = "Open an apartment detail page and submit a visit request. The owner can accept, reject or reschedule it from their dashboard."
        elif any(w in question for w in ["safe","verify","trust"]):
            answer = "Check owner verification status, listing details and tenant reviews. This demo does not independently verify property safety or ownership."
        else:
            answer = "Try searching by city, maximum rent and bedroom count. This is the local fallback assistant; connect an AI API to enable generative answers."
    return render_template("chatbot.html", answer=answer)

@app.route("/admin")
@role_required("admin")
def admin():
    return render_template("admin_dashboard.html", users=User.query.count(), apartments=Apartment.query.count(), reports=0)

@app.errorhandler(403)
def forbidden(e): return render_template("error.html", code=403, message="You do not have permission to access this page."), 403
@app.errorhandler(404)
def not_found(e): return render_template("error.html", code=404, message="The page or apartment was not found."), 404
@app.errorhandler(413)
def too_large(e): return "Upload too large. Maximum file size is 5 MB.", 413

# Make saved apartments available to tenant templates.
User.saved_apartments = db.relationship("Apartment", secondary=favorites, lazy="dynamic")

with app.app_context():
    db.create_all()
    seed_data()

if __name__ == "__main__":
    app.run(debug=True)
