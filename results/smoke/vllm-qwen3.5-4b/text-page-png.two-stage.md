# Reading a Page Region by Region

## 1. Finding the regions

A page is read by first finding its regions and then recognising each one. The two steps fail in different ways, so they are timed apart. A region that is missed loses its text, and a region that is found twice repeats it, which is why the boxes are compared before anything else is done with them.

The order of the regions matters as much as their number. A reader goes down the first column and then down the second, and a result that crosses from one to the other in the middle of a sentence is of little use to the programs that read it afterwards.

## 2. Reading them

Each region is cut out of the page and sent on
its own. Small crops are quick to read and can
be read side by side, up to a limit that keeps
the engine busy without filling its queue.
The limit is set once, for the whole run, and every
document shares it.

A region that cannot be read is reported as failed, never as empty. A page with no words and a page whose words were lost must not look the same to the program that receives the result.

Table 1. Time spent in each step for one document.

<table>
    <thead>
        <tr>
            <th>Step</th>
            <th>Pages</th>
            <th>Seconds</th>
            <th>Share</th>
        </tr>
    </thead>
    <tbody>
        <tr>
            <td>Rasterise</td>
            <td>128</td>
            <td>3.1</td>
            <td>4 %</td>
        </tr>
        <tr>
            <td>Layout</td>
            <td>128</td>
            <td>41.7</td>
            <td>49 %</td>
        </tr>
        <tr>
            <td>Recognition</td>
            <td>128</td>
            <td>40.2</td>
            <td>47 %</td>
        </tr>
    </tbody>
</table>

The spread of the times is their variance:

$$
\sigma ^ { 2 } = { \frac { 1 } { n } } \sum _ { i = 1 } ^ { n } \left( x _ { i } - \mu \right) ^ { 2 }
$$

(1)

Here the times of n pages are compared with their mean. A large value says that some pages take much longer than others, which is what decides how many of them are worth working on at once.
