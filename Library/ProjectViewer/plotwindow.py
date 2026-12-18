from PyQt5.QtWidgets import QMainWindow, QVBoxLayout, QWidget
from matplotlib import colormaps
from matplotlib.cm import ScalarMappable
from matplotlib.colors import Normalize
from matplotlib.lines import Line2D
from matplotlib.pyplot import Figure
from pathlib import Path
from PyQt5.Qt import Qt
from PyQt5.uic import loadUi
from Library.comset import read_settings, write_settings
from numpy import array, isnan, where, nan, linspace, unique, ones, intersect1d, abs as npabs
from pandas import to_datetime
import mplcursors
from PyQt5.QtCore import QTimer
from matplotlib.backends.backend_qt5agg import (
    FigureCanvas, NavigationToolbar2QT as NavigationToolbar
)
from Library.ProjectViewer.Plotsettings import SettingsWindow
from Library.helperFunctions import outlierTest
import logging

logger = logging.getLogger('Library.ProjectViewer.plotwindow')
logger.setLevel(logging.DEBUG)

NO_COLORKEY = '(none)'
COLORMAPS = ['turbo', 'viridis', 'plasma', 'coolwarm', 'nipy_spectral', 'jet', 'tab10', 'tab20', 'Set1']
QUALITATIVE_COLORMAPS = ('tab10', 'tab20', 'Set1')
MISSING_LABEL = 'n/a'
MISSING_COLOR = 'lightgrey'
# numeric columns with more distinct values than this get a colorbar instead of a legend
MAX_NUMERIC_GROUPS = 12
MAX_LEGEND_ENTRIES = 40


def to_float(values):
    """Convert to a float array; everything that is not a number becomes nan."""
    result = []
    for value in values:
        try:
            result.append(float(value))
        except (TypeError, ValueError):
            result.append(nan)
    return array(result, dtype=float)


def float_or_raw(values):
    """Convert to a float array if every value is a number, otherwise return the values unchanged."""
    try:
        return array([float(value) for value in values])
    except (TypeError, ValueError):
        return values


def is_missing(value):
    return value is None or str(value).strip().lower() in ('', 'nan', 'none', 'nat')


class PlotWindow(QMainWindow):
    def __init__(self, data, path=Path('UIFiles/Project_plotter.ui'), parent=None):
        self.data = data
        self.widget = parent
        self.settingsWindow = False
        self.active_annotations = []
        self.cursors = []
        self.hidden_groups = set()
        super(QWidget, self).__init__(parent)
        loadUi(path, self)
        self.allaxes = []
        self.colors = ['orange', 'red', 'blue', 'green',
                       'mediumspringgreen', 'forestgreen', 'yellowgreen',
                       'khaki', 'darkorange', 'indianred']
        self.load_plot_settings()
        self.initialize_plot()
        self.setOutliervalues()
        self.setGroupingValues()
        self.plot()
        self.settings_button.clicked.connect(self.open_settings)
        self.OutlierCheck.toggled.connect(self.plot)
        self.pval_edit.editingFinished.connect(self.plot)
        self.Windowlen_edit.editingFinished.connect(self.plot)
        self.zscore_edit.editingFinished.connect(self.plot)
        self.colorkey_box.currentIndexChanged.connect(self.colorkey_changed)
        self.colormap_box.currentIndexChanged.connect(self.plot)
        self.legend_check.toggled.connect(self.plot)
        self.stopped_check.toggled.connect(self.plot)
        self.connect_check.toggled.connect(self.plot)
        QTimer.singleShot(100, self.adjust_initial_layout)
        logger.info("Plot window initialized")

    def setOutliervalues(self):
        self.OutlierCheck.setChecked(self.Outliertest)
        self.pval_edit.setValue(self.pval)
        self.Windowlen_edit.setValue(self.lenwindow)
        self.zscore_edit.setValue(self.zfactor)

    def getOutlierValues(self):
        self.Outliertest = self.OutlierCheck.isChecked()
        self.pval = self.pval_edit.value()
        self.lenwindow = self.Windowlen_edit.value()
        self.zfactor = self.zscore_edit.value()

    def setGroupingValues(self):
        self.colorkey_box.addItems([NO_COLORKEY] + [str(key) for key in self.data.keys()])
        self.colorkey_box.setCurrentIndex(max(self.colorkey_box.findText(self.colorkey), 0))
        self.colormap_box.addItems(COLORMAPS)
        self.colormap_box.setCurrentIndex(max(self.colormap_box.findText(self.plotcolormap), 0))
        self.legend_check.setChecked(self.showlegend)
        self.stopped_check.setChecked(self.showstopped)
        self.connect_check.setChecked(self.connectpoints)

    def getGroupingValues(self):
        # itemText instead of currentText: the box is editable and may hold a half typed name
        colorkey = self.colorkey_box.itemText(self.colorkey_box.currentIndex())
        self.colorkey = '' if colorkey == NO_COLORKEY else colorkey
        self.plotcolormap = self.colormap_box.currentText()
        self.showlegend = self.legend_check.isChecked()
        self.showstopped = self.stopped_check.isChecked()
        self.connectpoints = self.connect_check.isChecked()

    def colorkey_changed(self):
        self.hidden_groups.clear()
        self.plot()

    def open_settings(self):
        self.settingsWindow = SettingsWindow(self.data, parent=self)
        self.settingsWindow.show()

    def closeEvent(self, event):
        windowsettings = read_settings('windowsizes')
        windowsettings['plotwindow']['height'] = self.height()
        windowsettings['plotwindow']['width'] = self.width()
        write_settings(windowsettings,'windowsizes')
        self.getOutlierValues()
        self.getGroupingValues()
        settings = read_settings('proj_plot_Settings')
        for key in settings:
            settings[key] = self.__dict__[key]
        write_settings(settings,'proj_plot_Settings')
        if self.settingsWindow:
            self.settingsWindow.close()
            self.settingsWindow = False

    def adjust_initial_layout(self):
        try:
            self.fig.tight_layout()
            self.fig.canvas.draw_idle()
        except Exception as e:
            logger.warning(f"Initial layout adjustment failed: {e}")



    def load_plot_settings(self):
        self.display_settings = read_settings('display_settings')
        self.windowsettings = read_settings('windowsizes')
        height = self.windowsettings['plotwindow']['height']
        width = self.windowsettings['plotwindow']['width']
        self.resize(width, height)
        settings = read_settings('proj_plot_Settings')
        for key in settings:
            self.__dict__[key] = settings[key]

    def set_xlimits(self):
        if self.xmin == 'auto' and self.xmax == 'auto':
            return
        if self.xmin == 'auto':
            self.ax.set_xlim(right=self.xmax)
        elif self.xmax == 'auto':
            self.ax.set_xlim(left=self.xmin)
        else:
            self.ax.set_xlim(left=self.xmin, right=self.xmax)

    def set_ylimits(self, ax, min, max):
        if min == 'auto' and max == 'auto':
            return
        if min == 'auto':
            ax.set_ylim(top=max)
        elif max == 'auto':
            ax.set_ylim(bottom=min)
        else:
            ax.set_ylim(bottom=min, top=max)

    def plotOutliers(self):
        inds = self.activinds
        testdata = {key: to_float(self.data[key]) for key in ['fm', 'fm_sig', 'user_label_nr']}
        for values in testdata.values():
            inds = inds[~isnan(values[inds])]
        if len(inds) < max(self.lenwindow, 1):
            self.Errorlabel.setText("Not enough data for the outlier test")
            return
        testdata = {key: values[inds] for key, values in testdata.items()}
        testdata['target_id'] = self.data['target_id'][inds]
        try:
            badinds = outlierTest(testdata, self.lenwindow, self.pval, self.zfactor, ratio=0.7)
            if len(badinds) == 0:
                return
            # back to row numbers of the full data set, without the hidden groups
            badinds = intersect1d(inds[badinds], self.visible_inds)
            for ax, y, form in self.plotted:
                ax.plot(self.x[badinds], y[badinds], form, color='k', zorder=1000, markersize=10)
        except Exception as e:
            self.Errorlabel.setText(f"Error: {e}")

    def get_x_values(self):
        if self.xkey == 'target_pressed':
            return to_datetime([None if is_missing(val) else str(val) for val in self.data[self.xkey]],
                               errors='coerce', format='%Y-%m-%d').to_numpy()
        return float_or_raw(self.data[self.xkey])

    def make_groups(self):
        """
        Sort the rows into groups with the same value of the selected color key.
        self.groups is a list of (label, row numbers, color). For numeric columns with many different
        values, self.color_values and self.color_norm are set instead and a continuous scale is used.
        """
        self.groups = []
        self.color_values = None
        self.color_norm = None
        if self.colorkey == '':
            return
        values = self.data[self.colorkey]
        missing = array([is_missing(value) for value in values], dtype=bool)
        numbers = to_float(values)
        numeric = not isnan(numbers[~missing]).any()
        keys = numbers if numeric else array([str(value) for value in values])
        unique_keys = unique(keys[~missing])

        if numeric and len(unique_keys) > MAX_NUMERIC_GROUPS:
            self.color_values = numbers
            self.color_norm = Normalize(unique_keys[0], unique_keys[-1])
            return

        for key, color in zip(unique_keys, self.group_colors(len(unique_keys))):
            label = f'{key:.10g}' if numeric else str(key)
            self.groups.append((label, where(~missing & (keys == key))[0], color))
        if missing.any():
            self.groups.append((MISSING_LABEL, where(missing)[0], MISSING_COLOR))

    def group_colors(self, n):
        cmap = colormaps[self.plotcolormap]
        if self.plotcolormap in QUALITATIVE_COLORMAPS:
            if n <= cmap.N:
                return [cmap(i) for i in range(n)]
            cmap = colormaps['turbo']  # not enough distinct colors
        return [cmap(value) for value in linspace(0.05, 0.95, n)]

    def continuous_colormap(self):
        name = 'turbo' if self.plotcolormap in QUALITATIVE_COLORMAPS else self.plotcolormap
        return colormaps[name]

    def find_visible_rows(self):
        """Row numbers of active, stopped and all visible points, without groups hidden in the legend."""
        visible = ones(len(self.x), dtype=bool)
        for label, inds, _ in self.groups:
            if label in self.hidden_groups:
                visible[inds] = False
        # read 'stop' on every plot: it can be changed in the table while this window is open
        stop = self.data['stop']
        self.activinds = where(stop == 0)[0]
        self.stoppedinds = where(stop == 1)[0]
        self.visible_active = where(visible & (stop == 0))[0]
        self.visible_stopped = where(visible & (stop == 1))[0] if self.showstopped else array([], dtype=int)
        self.visible_inds = array(sorted([*self.visible_active, *self.visible_stopped]), dtype=int)

    def get_sigma(self, key):
        if key + '_sig' not in self.data:
            return None
        return npabs(to_float(self.data[key + '_sig']))

    def draw_points(self, ax, y, y_key, i):
        """Draw one y column: active points in the series or group colors, stopped ones in grey."""
        form = self.forms[i]
        xsig = self.get_sigma(self.xkey)
        ysig = self.get_sigma(y_key)

        def errors(inds):
            return {'xerr': None if xsig is None else xsig[inds],
                    'yerr': None if ysig is None else ysig[inds]}

        def draw(inds, color, connect=False):
            if len(inds) == 0:
                return
            if connect:
                inds = inds[self.x[inds].argsort(kind='stable')]
            ax.errorbar(self.x[inds], y[inds], fmt=form, color=color, capsize=3,
                        linestyle='-' if connect else 'none', linewidth=1, **errors(inds))

        draw(self.visible_stopped, 'grey')
        active = self.visible_active
        if self.color_norm is not None:
            has_color = ~isnan(self.color_values[active])
            draw(active[~has_color], MISSING_COLOR)
            inds = active[has_color]
            if len(inds) == 0:
                return
            if self.connectpoints:
                order = active[self.x[active].argsort(kind='stable')]
                ax.plot(self.x[order], y[order], color=MISSING_COLOR, linewidth=1, zorder=1)
            cmap = self.continuous_colormap()
            values = self.color_values[inds]
            if xsig is not None or ysig is not None:
                ax.errorbar(self.x[inds], y[inds], fmt='none', ecolor=cmap(self.color_norm(values)),
                            capsize=0, **errors(inds))
            ax.scatter(self.x[inds], y[inds], c=values, cmap=cmap, norm=self.color_norm, marker=form, zorder=3)
        elif self.groups:
            for _, inds, color in self.groups:
                draw(intersect1d(inds, active), color, self.connectpoints)
        else:
            draw(active, self.ycolors[i], self.connectpoints)

    def add_hover(self, ax, y, form):
        """Tooltips: one invisible line over all visible points, so a point's index gives its row."""
        rows = self.visible_inds
        if len(rows) == 0:
            return
        line, = ax.plot(self.x[rows], y[rows], form, alpha=0)
        cursor = mplcursors.cursor(line, hover=True)
        self.cursors.append(cursor)
        fields = [('Project', 'project'), ('target_id', 'target_id'), ('Magazine', 'magazine'),
                  ('CO2', 'co2_final')]
        if self.colorkey and self.colorkey not in [key for _, key in fields]:
            fields.append((self.colorkey, self.colorkey))

        @cursor.connect("add")
        def on_add(sel):
            for annotation in self.active_annotations:
                annotation.set_visible(False)
            row = rows[int(round(sel.index))]
            sel.annotation.set_text('\n'.join(
                f"{name}: {self.data[key][row]}".replace('$', r'\$') for name, key in fields if key in self.data))
            self.active_annotations.append(sel.annotation)
            self.fig.canvas.draw_idle()

    def draw_legend(self, fontsize):
        self.legend_entries = {}
        if not self.showlegend or not self.groups or not self.plotted:
            return
        # with several y axes the color shows the group and the marker the y axis
        several_axes = len(self.plotted) > 1
        marker = 'o' if several_axes else self.plotted[0][2]
        groups = self.groups[:MAX_LEGEND_ENTRIES]
        handles = [Line2D([], [], linestyle='none', marker=marker, color=color) for _, _, color in groups]
        labels = [label.replace('$', r'\$') for label, _, _ in groups]
        if len(self.groups) > len(groups):
            handles.append(Line2D([], [], linestyle='none'))
            labels.append(f'+{len(self.groups) - len(groups)} more')
        if several_axes:
            for ax, _, form in self.plotted:
                handles.append(Line2D([], [], linestyle='none', marker=form, color='k'))
                labels.append(ax.get_ylabel())
        # the last axes is on top and therefore the one that receives the mouse clicks
        legend = self.allaxes[-1].legend(handles, labels, title=self.colorkey, loc='best',
                                         fontsize=fontsize * 0.7, title_fontsize=fontsize * 0.7,
                                         ncols=1 + (len(labels) - 1) // 15)
        for (label, _, _), handle, text in zip(groups, legend.legend_handles, legend.get_texts()):
            for artist in (handle, text):
                artist.set_picker(True)
                self.legend_entries[artist] = label
                if label in self.hidden_groups:
                    artist.set_alpha(0.3)

    def on_pick(self, event):
        """Hide or show a group by clicking its legend entry."""
        label = self.legend_entries.get(event.artist)
        if label is None or self.toolbar.mode:
            return
        self.hidden_groups ^= {label}
        # redraw after the event is done, as the clicked legend is removed by it
        QTimer.singleShot(0, self.plot)

    def plot(self, *_):
        """
        Main plotting routine. Creates a twin y-axis for each ykey and positions
        their right spine 'outward' so tick labels + ylabel do not overlap.
        """
        self.getOutlierValues()
        self.getGroupingValues()
        if getattr(self, "_resizing", False):
            return

        fontsize = self.display_settings.get('fontsize', 10)
        for cursor in self.cursors:
            cursor.remove()
        self.cursors.clear()
        self.active_annotations.clear()
        self.allaxes.clear()
        self.plotted = []  # (axes, y values, marker) of every y column
        self.legend_entries = {}
        self.fig.clear()
        self.ax = self.fig.add_subplot(111)
        self.ax.set_yticks([])
        self.Errorlabel.setText("")
        if self.xkey == '':
            self.fig.canvas.draw_idle()
            return

        self.x = self.get_x_values()
        self.make_groups()
        self.find_visible_rows()
        if self.color_norm is not None and self.showlegend:
            # before the twin axes are created, as they take over the position of the host axis
            colorbar = self.fig.colorbar(ScalarMappable(self.color_norm, self.continuous_colormap()),
                                         ax=self.ax, location='top', aspect=50, pad=0.02)
            colorbar.set_label(self.colorkey, fontsize=fontsize * 0.8)
            colorbar.ax.tick_params(labelsize=fontsize * 0.7)

        # cumulative outward offset (in points). we'll increment it after measuring each axis.
        cumulative_offset_points = 0.0
        # small base padding (points) to keep distance from main plot
        base_padding_points = 6.0

        for i, y_key in enumerate(self.ykeys):
            if y_key == '':
                continue
            y = float_or_raw(self.data[y_key])

            # create a new twin y-axis
            ax = self.ax.twinx()
            self.allaxes.append(ax)
            self.plotted.append((ax, y, self.forms[i]))

            self.add_hover(ax, y, self.forms[i])
            self.draw_points(ax, y, y_key, i)

            # when colored by group, the axis color has no meaning
            ax.yaxis.label.set_color('k' if self.colorkey else self.ycolors[i])
            ax.set_ylabel(self.ylabels[i], fontsize=fontsize)
            ax.tick_params(axis='y', which='major', labelsize=fontsize)
            self.set_ylimits(ax, self.ymins[i], self.ymaxs[i])

            offset_points = cumulative_offset_points + base_padding_points
            ax.spines['right'].set_position(('outward', offset_points + i * fontsize * 1.5))
            cumulative_offset_points += self.axis_width_points(ax) + base_padding_points

        if self.Outliertest:
            try:
                self.plotOutliers()
            except Exception as e:
                logger.warning(f"Error plotting outliers: {e}")
        self.draw_legend(fontsize)

        # host axis final formatting
        self.ax.set_xlabel(self.xlabel, fontsize=fontsize)
        self.ax.tick_params(axis='x', which='major', labelsize=fontsize, rotation=90)
        self.set_xlimits()

        self.fig.tight_layout()
        self.fig.canvas.draw_idle()
        self.toolbar.update()  # the zoom history belongs to the removed axes

    def axis_width_points(self, ax):
        """Width of the tick labels and the label of a y-axis in points."""
        self.fig.canvas.draw()
        renderer = self.fig.canvas.get_renderer()
        boxes = [label.get_window_extent(renderer=renderer)
                 for label in [*ax.get_yticklabels(), ax.yaxis.get_label()]]
        width_pixels = max(box.x1 for box in boxes) - min(box.x0 for box in boxes)
        return width_pixels * 72.0 / self.fig.dpi

    def initialize_plot(self):
        p = self.plot_widget.palette()
        p.setColor(self.backgroundRole(), Qt.white)
        self.setPalette(p)

        plot_layout = QVBoxLayout(self.plot_widget)

        self.fig = Figure()
        canvas = FigureCanvas(self.fig)
        self.toolbar = NavigationToolbar(canvas, self)
        self.addToolBar(Qt.BottomToolBarArea, self.toolbar)
        canvas.mpl_connect("pick_event", self.on_pick)
        canvas.mpl_connect("button_press_event", self.clear_annotations)
        plot_layout.addWidget(canvas)

        # create a single host axis (standard Matplotlib Axes)
        self.ax = self.fig.add_subplot(111)
        self.ax.set_yticks([])

        self.fig.subplots_adjust(left=0.1, top=0.95, right=0.9, bottom=0.05)

    def clear_annotations(self, event=None):
        for ann in self.active_annotations:
            try:
                ann.set_visible(False)
            except:
                pass
        self.active_annotations.clear()
        self.fig.canvas.draw_idle()

    def resizeEvent(self, event):
        self._resizing = True
        super().resizeEvent(event)

        try:
            self.fig.tight_layout()
            self.fig.canvas.draw_idle()
        finally:
            self._resizing = False
