"""Paint Runa's illustrated punctuation in the space above her own viewport."""

from gi.repository import GdkPixbuf, Gtk
from functools import lru_cache


class ThoughtMarks:
    def __init__(self,parent,assets,ignore_pointer):
        self.parent=parent
        self.popup=Gtk.Window(type=Gtk.WindowType.POPUP)
        self.popup.set_transient_for(parent)
        self.popup.set_accept_focus(False)
        self.popup.set_focus_on_map(False)
        self.popup.set_app_paintable(True)
        visual=parent.get_screen().get_rgba_visual()
        if visual:self.popup.set_visual(visual)
        self.popup.connect("realize",ignore_pointer)
        self.popup.connect_after("map",ignore_pointer)
        self.image=Gtk.Image()
        self.popup.add(self.image)
        self.sprites=[GdkPixbuf.Pixbuf.new_from_file(str(assets/name))
                      for name in ("thought-question.png","thought-idea.png")]
        self.frame=None
        self.position=None
        self.last_data=None
        parent.connect("configure-event",self.follow_parent)

    def follow_parent(self,*_):
        if self.last_data:self.draw(self.last_data)
        return False

    def hide(self):
        self.frame=None
        self.last_data=None
        self.popup.hide()

    @lru_cache(maxsize=96)
    def scaled_sprite(self,index,size):
        sprite=self.sprites[index]
        width=max(1,round(sprite.get_width()*size/sprite.get_height()))
        return sprite.scale_simple(width,size,GdkPixbuf.InterpType.BILINEAR)

    def draw(self,data):
        if not data:
            self.hide()
            return
        self.last_data=data
        head_x,head_y,height,*amounts=data
        width=max(1,round(height*.24))
        band=max(1,round(height*.128))
        x,y=self.parent.get_position()
        cx,cy=round(x+head_x),round(y+head_y)
        area=self.parent.get_display().get_monitor_at_point(cx,cy).get_workarea()
        left,top=cx-width//2,cy-band
        if top<area.y:
            # At the physical top edge use the clear space beside the hair.
            left=cx+(round(.095*height) if cx<area.x+area.width/2 else -width-round(.095*height))
        left=max(area.x,min(left,area.x+area.width-width))
        top=max(area.y,min(top,area.y+area.height-band))
        if self.position!=(left,top):
            self.popup.move(left,top)
            self.position=left,top
        frame=(height,*amounts)
        if frame!=self.frame:
            self.frame=frame
            image=GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB,True,8,width,band)
            image.fill(0)
            for i,amount in enumerate(amounts):
                if not amount:continue
                size=max(1,round(height*(.064,.064,.092,.102)[i]*amount/100))
                sprite=self.scaled_sprite(int(i==3),size)
                w=sprite.get_width()
                dx=round((width-w)/2+(-.077,.077,0,0)[i]*height)
                dy=round(band-size-(.006 if i<2 else .018)*height)
                sprite.composite(image,dx,dy,w,size,dx,dy,1,1,GdkPixbuf.InterpType.NEAREST,255)
            self.image.set_from_pixbuf(image)
            self.popup.resize(width,band)
        if not self.popup.get_visible():self.popup.show_all()

    def close(self):
        self.last_data=None
        self.scaled_sprite.cache_clear()
        self.popup.destroy()
