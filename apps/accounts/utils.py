
def user_display(user):
    name =  user.get_full_name() or user.email
    return name.split('@')[0]  # Return the part before the '@' symbol